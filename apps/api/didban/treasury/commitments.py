"""Contractual loan schedules and guarantees with approved treasury effects."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger.journal_inputs import digest, money, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.commitment_models import LoanInstallment, TreasuryCommitment
from didban.persistence.journal_models import Journal
from didban.persistence.treasury_models import TreasuryDocument
from didban.trade import orders
from didban.treasury import service

Kind = Literal["loan", "guarantee_given", "guarantee_received"]
LoanClass = Literal["short_term", "long_term"]
Status = Literal["registered", "active", "settled", "released"]
EVENTS = frozenset({"loan_draw", "loan_payment", "guarantee_record", "guarantee_release"})
COMPONENTS = ("principal_irr", "interest_irr", "penalty_irr")


@dataclass(frozen=True)
class InstallmentInput:
    due_date: date
    principal_irr: str
    interest_irr: str
    penalty_irr: str


@dataclass(frozen=True)
class CommitmentInput:
    kind: Kind
    counterparty_id: uuid.UUID
    branch_id: uuid.UUID | None
    document_date: date
    maturity_date: date
    amount_irr: str
    reference: str
    evidence: str
    bank_account_id: uuid.UUID | None = None
    loan_class: LoanClass | None = None
    installments: tuple[InstallmentInput, ...] = ()


@dataclass(frozen=True)
class InstallmentRecord:
    position: int
    due_date: date
    scheduled: dict[str, str]
    paid: dict[str, str]
    remaining: dict[str, str]


@dataclass(frozen=True)
class CommitmentRecord:
    id: uuid.UUID
    kind: str
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    bank_account_id: uuid.UUID | None
    loan_class: str | None
    document_date: date
    maturity_date: date
    amount_irr: str
    reference: str
    evidence: str
    status: Status
    installments: tuple[InstallmentRecord, ...]


def _lock(session: Session, key: str) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


def lock(session: Session, company_id: uuid.UUID, commitment_id: uuid.UUID) -> None:
    _lock(session, f"didban.treasury.commitment:{company_id}:{commitment_id}")


def _scope(access: CompanyAccess):
    if access.branch_scope == "all":
        return ()
    branch = TreasuryCommitment.branch_id
    return (or_(branch.is_(None), branch.in_(access.branch_ids)),)


def get_row(
    session: Session, access: CompanyAccess, commitment_id: uuid.UUID
) -> TreasuryCommitment:
    row = session.scalar(
        select(TreasuryCommitment).where(
            TreasuryCommitment.company_id == access.company_id,
            TreasuryCommitment.id == commitment_id,
            *_scope(access),
        )
    )
    if row is None:
        raise NotFoundError("treasury commitment not found")
    return row


def events(
    session: Session,
    row: TreasuryCommitment,
    *,
    exclude: uuid.UUID | None = None,
) -> list[tuple[TreasuryDocument, uuid.UUID]]:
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
            TreasuryDocument.company_id == row.company_id,
            TreasuryDocument.scope_id == row.id,
            TreasuryDocument.kind.in_(EVENTS),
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
    if exclude is not None:
        query = query.where(Journal.id != exclude)
    return [(document, journal_id) for document, journal_id in session.execute(query)]


def paid(documents: list[TreasuryDocument], position: int) -> dict[str, Decimal]:
    matches = [
        document.payload
        for document in documents
        if document.kind == "loan_payment" and document.payload["installment_position"] == position
    ]
    return {
        field: sum((Decimal(row[field]) for row in matches), Decimal(0)) for field in COMPONENTS
    }


def _record(session: Session, row: TreasuryCommitment) -> CommitmentRecord:
    documents = [document for document, _ in events(session, row)]
    states = {document.kind for document in documents}
    installments: list[InstallmentRecord] = []
    for entry in session.scalars(
        select(LoanInstallment)
        .where(
            LoanInstallment.company_id == row.company_id,
            LoanInstallment.commitment_id == row.id,
        )
        .order_by(LoanInstallment.position)
    ):
        totals = paid(documents, entry.position)
        scheduled = {field: getattr(entry, field) for field in COMPONENTS}
        installments.append(
            InstallmentRecord(
                entry.position,
                entry.due_date,
                {field: money(amount) for field, amount in scheduled.items()},
                {field: money(amount) for field, amount in totals.items()},
                {field: money(amount - totals[field]) for field, amount in scheduled.items()},
            )
        )
    status: Status = "registered"
    if "loan_draw" in states:
        status = (
            "settled"
            if all(
                all(amount == "0" for amount in installment.remaining.values())
                for installment in installments
            )
            else "active"
        )
    if "guarantee_record" in states:
        status = "released" if "guarantee_release" in states else "active"
    return CommitmentRecord(
        row.id,
        row.kind,
        row.branch_id,
        row.counterparty_id,
        row.bank_account_id,
        row.loan_class,
        row.document_date,
        row.maturity_date,
        money(row.amount_irr),
        row.reference,
        row.evidence,
        status,
        tuple(installments),
    )


def get(session: Session, access: CompanyAccess, commitment_id: uuid.UUID) -> CommitmentRecord:
    access.require("treasury_commitments", "view")
    return _record(session, get_row(session, access, commitment_id))


def list_commitments(
    session: Session,
    access: CompanyAccess,
    *,
    kind: Kind | None,
    due_through: date | None,
    offset: int,
    limit: int | None,
    overlaps_from: date | None = None,
    overlaps_through: date | None = None,
    branch_id: uuid.UUID | None = None,
) -> list[CommitmentRecord]:
    access.require("treasury_commitments", "view")
    query = select(TreasuryCommitment).where(
        TreasuryCommitment.company_id == access.company_id, *_scope(access)
    )
    if kind is not None:
        query = query.where(TreasuryCommitment.kind == kind)
    if due_through is not None:
        query = query.where(TreasuryCommitment.maturity_date <= due_through)
    if overlaps_from is not None:
        query = query.where(TreasuryCommitment.maturity_date >= overlaps_from)
    if overlaps_through is not None:
        query = query.where(TreasuryCommitment.document_date <= overlaps_through)
    if branch_id is not None:
        query = query.where(TreasuryCommitment.branch_id == branch_id)
    return [
        _record(session, row)
        for row in session.scalars(
            query.order_by(
                TreasuryCommitment.maturity_date,
                TreasuryCommitment.id,
            )
            .offset(offset)
            .limit(limit)
        )
    ]


def _schedule(values: CommitmentInput, amount: Decimal) -> list[tuple[date, dict[str, Decimal]]]:
    if values.kind != "loan":
        return []
    if values.bank_account_id is None or values.loan_class is None or not values.installments:
        raise InvalidInputError(
            "provide a bank account, classification and schedule", field_name="installments"
        )
    schedule = []
    for entry in values.installments:
        if not values.document_date <= entry.due_date <= values.maturity_date:
            raise InvalidInputError(
                "installment date lies outside the contract", field_name="installments"
            )
        components = {
            field: service._whole_rial(getattr(entry, field), "installments", allow_zero=True)
            for field in COMPONENTS
        }
        if not any(components.values()):
            raise InvalidInputError(
                "installment amount must be positive", field_name="installments"
            )
        schedule.append((entry.due_date, components))
    if sum(parts["principal_irr"] for _, parts in schedule) != amount:
        raise InvalidInputError(
            "scheduled principal must equal contract principal", field_name="installments"
        )
    return sorted(schedule, key=lambda installment: installment[0])


def create(
    session: Session,
    access: CompanyAccess,
    *,
    values: CommitmentInput,
    request_key: str,
) -> CommitmentRecord:
    access = orders.lock_current_membership(session, access)
    access.require("treasury_commitments", "create")
    if values.branch_id is None and access.branch_scope != "all":
        raise PermissionDeniedError("company-wide commitments require access to all branches")
    require_branch(session, access, values.branch_id, lock=True)
    if values.maturity_date < values.document_date:
        raise InvalidInputError("maturity precedes the contract date", field_name="maturity_date")
    key = required_text(request_key, "idempotency_key", maximum=200)
    reference = required_text(values.reference, "reference", maximum=120)
    evidence = required_text(values.evidence, "evidence", maximum=240)
    amount = service._whole_rial(values.amount_irr, "amount_irr")
    material = digest(asdict(values))
    _lock(session, f"didban.treasury.commitment-request:{access.company_id}:{key}")
    saved = session.scalar(
        select(TreasuryCommitment).where(
            TreasuryCommitment.company_id == access.company_id,
            TreasuryCommitment.request_key == key,
        )
    )
    if saved is not None:
        if (saved.created_by, saved.request_digest) != (access.actor.user_id, material):
            raise ConflictError("commitment request already exists", field_name="idempotency_key")
        return get(session, access, saved.id)
    master_data.require_reference(
        session,
        access,
        record_id=values.counterparty_id,
        kind="counterparty",
        field_name="counterparty_id",
        branch_id=values.branch_id,
    )
    schedule = _schedule(values, amount)
    if values.bank_account_id is not None:
        account = master_data.require_reference(
            session,
            access,
            record_id=values.bank_account_id,
            kind="bank_account",
            field_name="bank_account_id",
            branch_id=values.branch_id,
        )
        if account.currency_code != "IRR":
            raise InvalidInputError("select a rial bank account", field_name="bank_account_id")
    row = TreasuryCommitment(
        id=uuid.uuid4(),
        company_id=access.company_id,
        kind=values.kind,
        counterparty_id=values.counterparty_id,
        bank_account_id=values.bank_account_id,
        branch_id=values.branch_id,
        loan_class=values.loan_class,
        document_date=values.document_date,
        maturity_date=values.maturity_date,
        amount_irr=amount,
        reference=reference,
        evidence=evidence,
        request_key=key,
        request_digest=material,
        created_by=access.actor.user_id,
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
            session.add_all(
                LoanInstallment(
                    company_id=row.company_id,
                    commitment_id=row.id,
                    position=position,
                    due_date=due_date,
                    **components,
                )
                for position, (due_date, components) in enumerate(schedule, start=1)
            )
            session.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise ConflictError("commitment reference already exists", field_name="reference") from exc
    record_audit(
        session, access, event="treasury.commitment_registered", detail={"id": str(row.id)}
    )
    return _record(session, row)
