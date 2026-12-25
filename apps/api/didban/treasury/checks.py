"""Checkbooks, identified checks, and their posted settlement and bank stages."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger import journals
from didban.ledger.journal_inputs import digest, money, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.check_models import Checkbook, CheckCancellation, TreasuryCheck
from didban.persistence.journal_models import Journal
from didban.persistence.models import ChartAccountRole
from didban.persistence.settlement_models import Settlement, SettlementPosting
from didban.persistence.treasury_models import TreasuryDocument
from didban.trade import orders
from didban.treasury import service

Direction = Literal["receipt", "payment"]
Status = Literal["registered", "outstanding", "presented", "cleared", "returned", "cancelled"]
CHECK_EVENTS = frozenset({"check_presentment", "check_clearance"})


@dataclass(frozen=True)
class CheckInput:
    direction: Direction
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    reference: str
    evidence: str
    instrument_date: date
    due_date: date
    amount_irr: str
    checkbook_id: uuid.UUID | None = None
    leaf_number: int | None = None
    replaces_check_id: uuid.UUID | None = None


@dataclass(frozen=True)
class CheckRecord:
    id: uuid.UUID
    direction: str
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    reference: str
    evidence: str
    instrument_date: date
    due_date: date
    amount_irr: str
    status: Status
    checkbook_id: uuid.UUID | None
    leaf_number: int | None
    replaces_check_id: uuid.UUID | None
    settlement_id: uuid.UUID | None
    presentment_id: uuid.UUID | None
    clearance_id: uuid.UUID | None
    cancellation_reason: str | None
    opening_journal_id: uuid.UUID | None
    number: str | None = None


@dataclass(frozen=True)
class Stage:
    document: TreasuryDocument
    journal_id: uuid.UUID


@dataclass(frozen=True)
class Recognition:
    journal_id: uuid.UUID
    position: int | None
    reversed: bool
    settlement_id: uuid.UUID | None = None


@dataclass(frozen=True)
class OpeningSource:
    journal_id: uuid.UUID
    position: int


def _lock(session: Session, key: str) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


def lock(session: Session, company_id: uuid.UUID, check_id: uuid.UUID) -> None:
    _lock(session, f"didban.treasury.check:{company_id}:{check_id}")


def get_row(session: Session, access: CompanyAccess, check_id: uuid.UUID) -> TreasuryCheck:
    row = session.scalar(
        select(TreasuryCheck).where(
            TreasuryCheck.company_id == access.company_id,
            TreasuryCheck.id == check_id,
            *_scope(access, TreasuryCheck.branch_id),
        )
    )
    if row is None:
        raise NotFoundError("check not found")
    return row


def _scope(access: CompanyAccess, branch):
    if access.branch_scope == "all":
        return ()
    return (or_(branch.is_(None), branch.in_(access.branch_ids)),)


def _write_branch(session: Session, access: CompanyAccess, branch_id: uuid.UUID | None) -> None:
    if branch_id is None and access.branch_scope != "all":
        raise PermissionDeniedError("company-wide checks require access to all branches")
    require_branch(session, access, branch_id, lock=True)


def _checkbook(session: Session, access: CompanyAccess, checkbook_id: uuid.UUID) -> Checkbook:
    row = session.scalar(
        select(Checkbook).where(
            Checkbook.company_id == access.company_id,
            Checkbook.id == checkbook_id,
            *_scope(access, Checkbook.branch_id),
        )
    )
    if row is None:
        raise NotFoundError("checkbook not found")
    return row


def bank(session: Session, access: CompanyAccess, check: TreasuryCheck) -> uuid.UUID | None:
    return (
        _checkbook(session, access, check.checkbook_id).bank_account_id
        if check.checkbook_id is not None
        else None
    )


def create_checkbook(
    session: Session,
    access: CompanyAccess,
    *,
    bank_account_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    reference: str,
    first_leaf: int,
    last_leaf: int,
) -> Checkbook:
    access = orders.lock_current_membership(session, access)
    access.require("checkbooks", "create")
    _write_branch(session, access, branch_id)
    if first_leaf > last_leaf:
        raise InvalidInputError("last leaf precedes first leaf", field_name="last_leaf")
    instrument = master_data.require_reference(
        session,
        access,
        record_id=bank_account_id,
        kind="bank_account",
        field_name="bank_account_id",
        branch_id=branch_id,
    )
    if instrument.currency_code != "IRR":
        raise InvalidInputError("select a rial bank account", field_name="bank_account_id")
    key = required_text(reference, "reference", maximum=120)
    _lock(session, f"didban.treasury.checkbook:{access.company_id}:{bank_account_id}")
    base = select(Checkbook).where(
        Checkbook.company_id == access.company_id, Checkbook.bank_account_id == bank_account_id
    )
    existing = session.scalar(base.where(Checkbook.reference == key))
    if existing is not None:
        if (existing.branch_id, existing.first_leaf, existing.last_leaf) != (
            branch_id,
            first_leaf,
            last_leaf,
        ):
            raise ConflictError("checkbook reference is already used", field_name="reference")
        return existing
    if instrument.bank_account_type != "current":
        raise InvalidInputError("select a current bank account", field_name="bank_account_id")
    if (
        session.scalar(
            base.where(Checkbook.first_leaf <= last_leaf, Checkbook.last_leaf >= first_leaf)
        )
        is not None
    ):
        raise ConflictError("checkbook leaf ranges overlap", field_name="first_leaf")
    row = Checkbook(
        id=uuid.uuid4(),
        company_id=access.company_id,
        bank_account_id=bank_account_id,
        branch_id=branch_id,
        reference=key,
        first_leaf=first_leaf,
        last_leaf=last_leaf,
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    return row


def list_checkbooks(session: Session, access: CompanyAccess) -> list[Checkbook]:
    access.require("checkbooks", "view")
    return list(
        session.scalars(
            select(Checkbook)
            .where(Checkbook.company_id == access.company_id, *_scope(access, Checkbook.branch_id))
            .order_by(Checkbook.reference, Checkbook.id)
        )
    )


def settled(session: Session, check: TreasuryCheck) -> tuple[Settlement, uuid.UUID, bool] | None:
    reversal = aliased(Journal)
    row = session.execute(
        select(Settlement, SettlementPosting.journal_id, reversal.id.is_not(None))
        .join(
            SettlementPosting,
            and_(
                SettlementPosting.company_id == Settlement.company_id,
                SettlementPosting.settlement_id == Settlement.id,
            ),
        )
        .outerjoin(
            reversal,
            and_(
                reversal.company_id == Settlement.company_id,
                reversal.reverses_id == SettlementPosting.journal_id,
                reversal.posted_at.is_not(None),
            ),
        )
        .where(Settlement.company_id == check.company_id, Settlement.treasury_check_id == check.id)
    ).one_or_none()
    return tuple(row) if row is not None else None


def recognition(session: Session, check: TreasuryCheck) -> Recognition | None:
    if check.opening_journal_id is not None:
        reversed_id = session.scalar(select(Journal.id).where(
            Journal.company_id == check.company_id,
            Journal.reverses_id == check.opening_journal_id,
            Journal.posted_at.is_not(None),
        ))
        return Recognition(
            check.opening_journal_id, check.opening_position, reversed_id is not None,
        )
    settlement = settled(session, check)
    if settlement is None:
        return None
    source, journal_id, reversed_ = settlement
    return Recognition(journal_id, None, reversed_, source.id)


def stages(
    session: Session, check: TreasuryCheck, *, exclude_journal_id: uuid.UUID | None = None
) -> dict[str, Stage]:
    reversal = aliased(Journal)
    query = (
        select(TreasuryDocument, Journal.id)
        .join(
            Journal,
            and_(
                Journal.company_id == TreasuryDocument.company_id,
                Journal.treasury_document_id == TreasuryDocument.id,
            ),
        )
        .where(
            TreasuryDocument.company_id == check.company_id,
            TreasuryDocument.scope_id == check.id,
            TreasuryDocument.kind.in_(CHECK_EVENTS),
            Journal.posted_at.is_not(None),
            ~select(reversal.id)
            .where(
                reversal.company_id == Journal.company_id,
                reversal.reverses_id == Journal.id,
                reversal.posted_at.is_not(None),
            )
            .exists(),
        )
    )
    if exclude_journal_id is not None:
        query = query.where(Journal.id != exclude_journal_id)
    return {row.kind: Stage(row, journal_id) for row, journal_id in session.execute(query)}


def _status(cancellation, settlement, chain) -> Status:
    if cancellation is not None:
        return "cancelled"
    if settlement is None:
        return "registered"
    if settlement.reversed:
        return "returned"
    if "check_clearance" in chain:
        return "cleared"
    return "presented" if "check_presentment" in chain else "outstanding"


def _record(session: Session, row: TreasuryCheck) -> CheckRecord:
    cancellation = session.get(CheckCancellation, (row.company_id, row.id))
    settlement = recognition(session, row)
    chain = stages(session, row)
    presented, cleared = chain.get("check_presentment"), chain.get("check_clearance")
    return CheckRecord(
        row.id,
        row.direction,
        row.branch_id,
        row.counterparty_id,
        row.reference,
        row.evidence,
        row.instrument_date,
        row.due_date,
        money(row.amount_irr),
        _status(cancellation, settlement, chain),
        row.checkbook_id,
        row.leaf_number,
        row.replaces_check_id,
        settlement.settlement_id if settlement else None,
        presented.document.id if presented else None,
        cleared.document.id if cleared else None,
        cancellation.reason if cancellation else None,
        row.opening_journal_id,
        numbering.document_number(session, row.company_id,
            "received_check" if row.direction == "receipt" else "issued_check", row.id),
    )


def get(session: Session, access: CompanyAccess, check_id: uuid.UUID) -> CheckRecord:
    access.require("checks", "view")
    return _record(session, get_row(session, access, check_id))


def list_checks(
    session: Session,
    access: CompanyAccess,
    *,
    due_from: date | None,
    due_through: date | None,
    direction: Direction | None,
    offset: int,
    limit: int | None,
    branch_id: uuid.UUID | None = None,
) -> list[CheckRecord]:
    access.require("checks", "view")
    if due_from and due_through and due_from > due_through:
        raise InvalidInputError("invalid due date range", field_name="due_from")
    query = select(TreasuryCheck).where(
        TreasuryCheck.company_id == access.company_id, *_scope(access, TreasuryCheck.branch_id)
    )
    if branch_id is not None:
        query = query.where(TreasuryCheck.branch_id == branch_id)
    if direction is not None:
        query = query.where(TreasuryCheck.direction == direction)
    if due_from is not None:
        query = query.where(TreasuryCheck.due_date >= due_from)
    if due_through is not None:
        query = query.where(TreasuryCheck.due_date <= due_through)
    return [
        _record(session, row)
        for row in session.scalars(
            query.order_by(TreasuryCheck.due_date, TreasuryCheck.id).offset(offset).limit(limit)
        )
    ]


def create(
    session: Session,
    access: CompanyAccess,
    *,
    values: CheckInput,
    request_key: str,
    opening: OpeningSource | None = None,
) -> CheckRecord:
    access = orders.lock_current_membership(session, access)
    access.require("checks", "import" if opening is not None else "create")
    _write_branch(session, access, values.branch_id)
    key = required_text(request_key, "idempotency_key", maximum=200)
    reference = required_text(values.reference, "reference", maximum=120)
    evidence = required_text(values.evidence, "evidence", maximum=240)
    amount = service._whole_rial(values.amount_irr, "amount_irr")
    material = digest((asdict(values), asdict(opening)) if opening is not None else asdict(values))
    _lock(session, f"didban.treasury.check-request:{access.company_id}:{key}")
    saved = session.scalar(
        select(TreasuryCheck).where(
            TreasuryCheck.company_id == access.company_id,
            TreasuryCheck.request_key == key,
        )
    )
    if saved is not None:
        if (saved.created_by, saved.request_digest) != (access.actor.user_id, material):
            raise ConflictError("check request already exists", field_name="idempotency_key")
        return _record(session, get_row(session, access, saved.id))
    _validate_new_check(session, access, values, amount)
    opening_version = _validate_opening(session, access, values, amount, opening)
    row = TreasuryCheck(
        id=uuid.uuid4(),
        company_id=access.company_id,
        created_by=access.actor.user_id,
        request_key=key,
        request_digest=material,
        opening_journal_id=opening.journal_id if opening else None,
        opening_version=opening_version,
        opening_position=opening.position if opening else None,
        **{**asdict(values), "amount_irr": amount, "reference": reference, "evidence": evidence},
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise ConflictError("check reference, leaf or replacement already exists") from exc
    numbering.issue_document_number(session, access,
        "received_check" if row.direction == "receipt" else "issued_check",
        row.id, row.instrument_date,
    )
    record_audit(session, access, event="treasury.check_registered", detail={"id": str(row.id)})
    return _record(session, row)


def _validate_opening(
    session: Session, access: CompanyAccess, values: CheckInput, amount: Decimal,
    opening: OpeningSource | None,
) -> int | None:
    if opening is None:
        return None
    source = journals.lock_opening_source(session, access, opening.journal_id)
    if source.revision.branch_id != values.branch_id or (
        source.revision.document_date < values.instrument_date
    ):
        raise InvalidInputError(
            "check does not match the opening journal", field_name="instrument_date",
        )
    role_name = "notes_receivable" if values.direction == "receipt" else "notes_payable"
    role = session.get(ChartAccountRole, (access.company_id, role_name))
    line = next((line for line in source.lines if line.position == opening.position), None)
    bank_id = _checkbook(session, access, values.checkbook_id).bank_account_id if (
        values.checkbook_id is not None
    ) else None
    claimed = session.scalar(select(func.coalesce(func.sum(TreasuryCheck.amount_irr), 0)).where(
        TreasuryCheck.company_id == access.company_id,
        TreasuryCheck.opening_journal_id == source.id,
        TreasuryCheck.opening_position == opening.position,
    ))
    if (
        line is None or role is None or line.account_id != role.account_id
        or line.side != ("debit" if values.direction == "receipt" else "credit")
        or values.counterparty_id not in (line.detail1_id, line.detail2_id)
        or (bank_id is not None and bank_id not in (line.detail1_id, line.detail2_id))
        or claimed + amount > line.amount_irr
    ):
        raise InvalidInputError(
            "the opening line cannot cover this check", field_name="source_position",
        )
    return source.version


def _validate_new_check(
    session: Session,
    access: CompanyAccess,
    values: CheckInput,
    amount: Decimal,
) -> None:
    master_data.require_reference(
        session,
        access,
        record_id=values.counterparty_id,
        kind="counterparty",
        field_name="counterparty_id",
        branch_id=values.branch_id,
    )
    if values.due_date < values.instrument_date:
        raise InvalidInputError("due date precedes the instrument date", field_name="due_date")
    if values.direction == "payment":
        if values.checkbook_id is None or values.leaf_number is None:
            raise InvalidInputError("select a checkbook leaf", field_name="leaf_number")
        book = _checkbook(session, access, values.checkbook_id)
        if (
            book.branch_id != values.branch_id
            or not book.first_leaf <= values.leaf_number <= book.last_leaf
        ):
            raise InvalidInputError(
                "select a leaf of the checkbook in this branch", field_name="leaf_number"
            )
    elif values.checkbook_id is not None or values.leaf_number is not None:
        raise InvalidInputError(
            "incoming checks use an external reference", field_name="checkbook_id"
        )
    if values.replaces_check_id is not None:
        lock(session, access.company_id, values.replaces_check_id)
        original = _record(session, get_row(session, access, values.replaces_check_id))
        if original.status not in {"returned", "cancelled"}:
            raise ConflictError("replace a returned or cancelled check")
        if (
            original.direction,
            original.branch_id,
            original.counterparty_id,
            original.amount_irr,
        ) != (values.direction, values.branch_id, values.counterparty_id, money(amount)):
            raise InvalidInputError(
                "replacement must identify the same obligation", field_name="replaces_check_id"
            )


def cancel(
    session: Session, access: CompanyAccess, check_id: uuid.UUID, *, reason: str
) -> CheckRecord:
    access = orders.lock_current_membership(session, access)
    access.require("checks", "approve")
    lock(session, access.company_id, check_id)
    row = get_row(session, access, check_id)
    _write_branch(session, access, row.branch_id)
    clean = required_text(reason, "reason", maximum=240)
    existing = session.get(CheckCancellation, (access.company_id, check_id))
    if existing is not None:
        if existing.reason != clean:
            raise ConflictError("check is already cancelled", field_name="reason")
        return _record(session, row)
    if recognition(session, row) is not None:
        raise ConflictError("reverse the recognition of this posted check")
    session.add(
        CheckCancellation(
            company_id=access.company_id,
            check_id=check_id,
            reason=clean,
            created_by=access.actor.user_id,
        )
    )
    session.flush()
    record_audit(session, access, event="treasury.check_cancelled", detail={"id": str(check_id)})
    return _record(session, row)


def require_available(
    session: Session, access: CompanyAccess, settlement: Settlement
) -> TreasuryCheck:
    row = get_row(session, access, settlement.instrument_id)
    if (
        (row.direction, row.counterparty_id, row.branch_id, row.amount_irr)
        != (
            settlement.direction,
            settlement.counterparty_id,
            settlement.branch_id,
            settlement.amount_irr,
        )
        or settlement.settlement_date < row.instrument_date
        or settlement.currency_code not in (None, "IRR")
    ):
        raise InvalidInputError(
            "check must match the settlement obligation", field_name="instrument_id"
        )
    if (
        session.get(CheckCancellation, (access.company_id, row.id)) is not None
        or recognition(session, row) is not None
    ):
        raise ConflictError("check is cancelled or already consumed", field_name="instrument_id")
    return row
