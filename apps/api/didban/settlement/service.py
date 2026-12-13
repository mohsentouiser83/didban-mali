"""Customer receipts and supplier payments through a cash box or bank account.

D03 and D04 govern the effects. A settlement records one payment instrument with
its own date and amount. It allocates that amount to open posted invoices of the
same counterparty and keeps any excess as a customer or supplier advance. The
journal stays a draft until an authorized person approves its exact version. The
allocations and the posting split are written in the same transaction as the
journal, and the database rejects any allocation above an invoice's balance.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Final, Literal, TypedDict, cast

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import (
    DraftInput,
    LineInput,
    Side,
    digest,
    money,
    required_text,
)
from didban.ledger.journal_references import require_branch
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable
from didban.persistence.settlement_models import (
    Settlement,
    SettlementAllocation,
    SettlementPosting,
)
from didban.persistence.trade_document_models import TradeDocument
from didban.trade import orders

Direction = Literal["receipt", "payment"]
InstrumentKind = Literal["cash_box", "bank_account"]
SettlementStatus = Literal["unprepared", "draft", "posted"]

VALUE_PATTERN: Final = r"^[0-9]{1,24}$"
MAX_REFERENCE: Final = 120
MAX_REQUEST_KEY: Final = 200
MAX_EVIDENCE_LENGTH: Final = 240
MAX_ALLOCATIONS: Final = 100
_WHOLE_RIAL = re.compile(VALUE_PATTERN)
_INSTRUMENT_ROLES: Final[dict[str, str]] = {"cash_box": "cash", "bank_account": "bank"}
# Each direction posts the instrument on one side and the invoice balance and
# advance on the other.
_DIRECTION_ROLES: Final[dict[str, dict[str, Side]]] = {
    "receipt": {"receivable_trade": "credit", "customer_advance": "credit"},
    "payment": {"payable_trade": "debit", "supplier_advance": "debit"},
}
_INSTRUMENT_SIDE: Final[dict[str, Side]] = {"receipt": "debit", "payment": "credit"}
_INVOICE_ROLE: Final = {"receipt": "receivable_trade", "payment": "payable_trade"}
_ADVANCE_ROLE: Final = {"receipt": "customer_advance", "payment": "supplier_advance"}
_COUNTERPARTY_MODULE: Final = {"receipt": "sales", "payment": "purchasing"}
_POLICY: Final = {
    "decision": "D03",
    "rules": ["Supplier advance and payment", "Collection"],
    "reference": "docs/financial-rules.md#purchase-to-payment",
    "summary": (
        "Record each payment instrument with its own date and amount, allocate within "
        "the open invoice balance, and keep any excess as an advance."
    ),
}
_AGING_BUCKETS: Final = ((0, "current"), (30, "1_30"), (60, "31_60"), (90, "61_90"))


@dataclass(frozen=True)
class SettlementInput:
    direction: Direction
    settlement_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    instrument_kind: InstrumentKind
    instrument_id: uuid.UUID
    amount_irr: str
    reference: str


@dataclass(frozen=True)
class AllocationInput:
    invoice_id: uuid.UUID
    amount_irr: str


@dataclass(frozen=True)
class PreparationInput:
    version: int | None
    evidence: str
    allocations: tuple[AllocationInput, ...]


class _AllocationEvidence(TypedDict):
    invoice_id: str
    invoice_reference: str
    invoice_date: str
    due_date: str | None
    invoice_irr: str
    open_before_irr: str
    amount_irr: str


class _Operation(TypedDict):
    policy: dict[str, object]
    source: dict[str, str | None]
    evidence: str
    account_mappings: dict[str, dict[str, int | str]]
    allocations: list[_AllocationEvidence]
    allocated_irr: str
    advance_irr: str


@dataclass(frozen=True)
class EntryRecord:
    account_code: str
    account_title: str
    side: str
    amount_irr: str


@dataclass(frozen=True)
class SettlementRecord:
    id: uuid.UUID
    direction: Direction
    settlement_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    counterparty_name: str
    instrument_kind: InstrumentKind
    instrument_id: uuid.UUID
    instrument_name: str
    amount_irr: str
    reference: str
    status: SettlementStatus
    journal_id: uuid.UUID | None
    journal_number: str | None
    version: int | None
    digest: str | None
    evidence: str | None
    allocated_irr: str | None
    advance_irr: str | None
    allocations: list[_AllocationEvidence]
    entries: tuple[EntryRecord, ...]
    posted_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class OpenItem:
    invoice_id: uuid.UUID
    order_id: uuid.UUID
    counterparty_id: uuid.UUID
    counterparty_name: str
    invoice_reference: str
    invoice_date: date
    due_date: date | None
    amount_irr: str
    settled_irr: str
    open_irr: str
    days_overdue: int | None
    aging_bucket: str


@dataclass(frozen=True)
class _AccountMapping:
    account: ChartAccount
    version: int


@dataclass(frozen=True)
class _Invoice:
    invoice_id: uuid.UUID
    order_id: uuid.UUID
    counterparty_id: uuid.UUID
    reference: str
    invoice_date: date
    branch_id: uuid.UUID | None
    due_date: date | None
    amount: Decimal


# --- Shared checks -------------------------------------------------------------


def _whole_rial(raw: str, field_name: str, *, positive: bool = True) -> Decimal:
    if not isinstance(raw, str) or not _WHOLE_RIAL.fullmatch(raw):
        raise InvalidInputError("enter a whole rial amount", field_name=field_name)
    value = Decimal(raw)
    if positive and value <= 0:
        raise InvalidInputError("the amount must be positive", field_name=field_name)
    return value


def _require_view(access: CompanyAccess) -> None:
    access.require("settlements", "view")


def _branch_visible(access: CompanyAccess, branch_id: uuid.UUID | None) -> bool:
    return branch_id is None or access.can_see_branch(branch_id)


def lock_invoice(session: Session, company_id: uuid.UUID, invoice_id: uuid.UUID) -> None:
    """Serialize allocations to one invoice; the database guard takes the same lock."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.settlement.invoice:{company_id}:{invoice_id}"},
    )


def _lock_settlement(session: Session, company_id: uuid.UUID, settlement_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.settlement:{company_id}:{settlement_id}"},
    )


def _settled_amounts(
    session: Session, company_id: uuid.UUID, direction: Direction, invoice_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    if not invoice_ids:
        return {}
    column = (
        SettlementAllocation.sales_invoice_id
        if direction == "receipt"
        else SettlementAllocation.purchase_invoice_id
    )
    rows = session.execute(
        select(column, func.sum(SettlementAllocation.amount_irr))
        .where(SettlementAllocation.company_id == company_id, column.in_(invoice_ids))
        .group_by(column)
    )
    return {invoice_id: amount for invoice_id, amount in rows}


def _invoices(
    session: Session,
    access: CompanyAccess,
    direction: Direction,
    *,
    counterparty_id: uuid.UUID | None = None,
    invoice_ids: Sequence[uuid.UUID] | None = None,
) -> list[_Invoice]:
    model = SalesInvoiceReceivable if direction == "receipt" else PurchaseInvoicePayable
    party = model.customer_id if direction == "receipt" else model.supplier_id
    query = (
        select(model, party, TradeDocument.document_date, TradeDocument.branch_id)
        .join(
            TradeDocument,
            and_(
                TradeDocument.company_id == model.company_id,
                TradeDocument.id == model.invoice_id,
            ),
        )
        .where(model.company_id == access.company_id)
        .order_by(TradeDocument.document_date, model.invoice_id)
    )
    if counterparty_id is not None:
        query = query.where(party == counterparty_id)
    if invoice_ids is not None:
        query = query.where(model.invoice_id.in_(invoice_ids))
    return [
        _Invoice(
            invoice_id=row.invoice_id,
            order_id=row.order_id,
            counterparty_id=party_id,
            reference=row.invoice_reference,
            invoice_date=invoice_date,
            branch_id=branch_id,
            due_date=row.due_date,
            amount=row.amount_irr,
        )
        for row, party_id, invoice_date, branch_id in session.execute(query)
        if _branch_visible(access, branch_id)
    ]


def _account_mappings(
    session: Session, company_id: uuid.UUID, direction: Direction, instrument_kind: str
) -> dict[str, _AccountMapping]:
    sides: dict[str, Side] = {
        _INSTRUMENT_ROLES[instrument_kind]: _INSTRUMENT_SIDE[direction],
        **_DIRECTION_ROLES[direction],
    }
    chart.lock_chart(session, company_id, for_posting=True)
    query = (
        select(ChartAccountRole, ChartAccount)
        .join(
            ChartAccount,
            and_(
                ChartAccount.company_id == ChartAccountRole.company_id,
                ChartAccount.id == ChartAccountRole.account_id,
            ),
        )
        .where(ChartAccountRole.company_id == company_id, ChartAccountRole.role.in_(sides))
        .order_by(ChartAccountRole.role)
        .with_for_update(of=ChartAccountRole, read=True)
        .execution_options(populate_existing=True)
    )
    mappings = {
        mapping.role: _AccountMapping(account, mapping.version)
        for mapping, account in session.execute(query)
    }
    if mappings.keys() != sides.keys():
        raise InvalidInputError(
            "configure the settlement accounts in the chart of accounts",
            field_name="account_mapping",
        )
    instrument_role = _INSTRUMENT_ROLES[instrument_kind]
    for role, normal in (
        (instrument_role, "debit"),
        (_INVOICE_ROLE[direction], "debit" if direction == "receipt" else "credit"),
        (_ADVANCE_ROLE[direction], "credit" if direction == "receipt" else "debit"),
    ):
        account = mappings[role].account
        allowed_detail = instrument_kind if role == instrument_role else "counterparty"
        if (
            not account.is_active
            or account.level != "subsidiary"
            or account.normal_balance != normal
            or account.code.startswith("9")
            or (account.detail1_required and account.detail1_type != allowed_detail)
            or (account.detail2_required and account.detail2_type != allowed_detail)
        ):
            raise InvalidInputError(
                "settlement roles require active subsidiary accounts with supported details",
                field_name="account_mapping",
            )
    return mappings


def _mapping_evidence(mappings: dict[str, _AccountMapping]) -> dict[str, dict[str, int | str]]:
    return {
        role: {
            "account_id": str(mapping.account.id),
            "account_version": mapping.account.version,
            "role_version": mapping.version,
        }
        for role, mapping in mappings.items()
    }


def _line(
    account: ChartAccount,
    side: Side,
    amount: Decimal,
    *,
    detail_type: str,
    detail_id: uuid.UUID,
    description: str,
) -> LineInput:
    return LineInput(
        account_id=account.id,
        side=side,
        amount=money(amount),
        unit="rial",
        detail1_id=detail_id if account.detail1_type == detail_type else None,
        detail2_id=detail_id if account.detail2_type == detail_type else None,
        description=description,
    )


# --- Settlement requests ---------------------------------------------------------


def _source(settlement: Settlement) -> dict[str, str | None]:
    return {
        "settlement_id": str(settlement.id),
        "direction": settlement.direction,
        "settlement_date": settlement.settlement_date.isoformat(),
        "branch_id": str(settlement.branch_id) if settlement.branch_id else None,
        "counterparty_id": str(settlement.counterparty_id),
        "instrument_kind": settlement.instrument_kind,
        "instrument_id": str(settlement.instrument_id),
        "amount_irr": money(settlement.amount_irr),
        "reference": settlement.reference,
    }


def _require_counterparty_access(access: CompanyAccess, direction: Direction) -> None:
    access.require(_COUNTERPARTY_MODULE[direction], "view")
    access.require("counterparties", "view")


def _validated_references(
    session: Session, access: CompanyAccess, settlement: Settlement, *, allow_inactive: bool
) -> tuple[str, str]:
    counterparty = master_data.require_reference(
        session,
        access,
        record_id=settlement.counterparty_id,
        kind="counterparty",
        field_name="counterparty_id",
        branch_id=settlement.branch_id,
        allow_inactive=allow_inactive,
    )
    instrument = master_data.require_reference(
        session,
        access,
        record_id=settlement.instrument_id,
        kind=settlement.instrument_kind,
        field_name="instrument_id",
        branch_id=settlement.branch_id,
        allow_inactive=allow_inactive,
    )
    if instrument.currency_code != "IRR":
        # Foreign-currency settlement follows D20 and is delivered with that package.
        raise InvalidInputError(
            "foreign-currency instruments require the D20 settlement workflow",
            field_name="instrument_id",
        )
    return counterparty.name, instrument.name


def _scoped_settlement(
    session: Session, access: CompanyAccess, settlement_id: uuid.UUID
) -> Settlement:
    # Settlement rows are append-only for the application role, so writers
    # serialize on the settlement advisory lock instead of a row lock.
    settlement = session.scalar(
        select(Settlement).where(
            Settlement.company_id == access.company_id, Settlement.id == settlement_id
        )
    )
    if settlement is None or not _branch_visible(access, settlement.branch_id):
        raise NotFoundError("settlement not found")
    _require_counterparty_access(access, cast(Direction, settlement.direction))
    return settlement


def create(
    session: Session, access: CompanyAccess, *, request_key: str, values: SettlementInput
) -> SettlementRecord:
    access = orders.lock_current_membership(session, access)
    access.require("settlements", "create")
    _require_counterparty_access(access, values.direction)
    if values.direction not in _DIRECTION_ROLES:
        raise InvalidInputError("unknown settlement direction", field_name="direction")
    if values.instrument_kind not in _INSTRUMENT_ROLES:
        raise InvalidInputError("unknown payment instrument", field_name="instrument_kind")
    if not _branch_visible(access, values.branch_id):
        raise PermissionDeniedError(
            "settlement is outside your branch scope", field_name="branch_id"
        )
    key = required_text(request_key, "idempotency_key", maximum=MAX_REQUEST_KEY)
    amount = _whole_rial(values.amount_irr, "amount_irr")
    reference = required_text(values.reference, "reference", maximum=MAX_REFERENCE)
    request_digest = digest(
        (
            values.direction,
            values.settlement_date,
            values.branch_id,
            values.counterparty_id,
            values.instrument_kind,
            values.instrument_id,
            money(amount),
            reference,
        )
    )
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.settlement.request:{access.company_id}:{values.direction}:{key}"},
    )
    saved = session.scalar(
        select(Settlement).where(
            Settlement.company_id == access.company_id,
            Settlement.direction == values.direction,
            Settlement.request_key == key,
        )
    )
    if saved is not None:
        if saved.request_digest != request_digest or saved.created_by != access.actor.user_id:
            raise ConflictError(
                "settlement request is already in use", field_name="idempotency_key"
            )
        return _record(session, access, saved)
    if values.branch_id is not None:
        require_branch(session, access, values.branch_id, lock=True)
    settlement = Settlement(
        id=uuid.uuid4(),
        company_id=access.company_id,
        direction=values.direction,
        settlement_date=values.settlement_date,
        branch_id=values.branch_id,
        counterparty_id=values.counterparty_id,
        instrument_kind=values.instrument_kind,
        instrument_id=values.instrument_id,
        amount_irr=amount,
        reference=reference,
        request_key=key,
        request_digest=request_digest,
        created_by=access.actor.user_id,
    )
    _validated_references(session, access, settlement, allow_inactive=False)
    session.add(settlement)
    session.flush()
    return _record(session, access, settlement)


# --- Preparation and approval ----------------------------------------------------


def _planned_allocations(
    session: Session,
    access: CompanyAccess,
    settlement: Settlement,
    requested: Sequence[AllocationInput],
) -> tuple[list[_AllocationEvidence], Decimal]:
    direction = cast(Direction, settlement.direction)
    if len(requested) > MAX_ALLOCATIONS:
        raise InvalidInputError(
            f"a settlement allocates to at most {MAX_ALLOCATIONS} invoices",
            field_name="allocations",
        )
    ids = [allocation.invoice_id for allocation in requested]
    if len(set(ids)) != len(ids):
        raise InvalidInputError("allocate to each invoice once", field_name="allocations")
    for invoice_id in sorted(set(ids)):
        lock_invoice(session, access.company_id, invoice_id)
    invoices = {
        invoice.invoice_id: invoice
        for invoice in _invoices(
            session,
            access,
            direction,
            counterparty_id=settlement.counterparty_id,
            invoice_ids=ids,
        )
    }
    settled = _settled_amounts(session, access.company_id, direction, ids)
    evidence: list[_AllocationEvidence] = []
    total = Decimal(0)
    for index, allocation in enumerate(requested):
        field = f"allocations.{index}"
        invoice = invoices.get(allocation.invoice_id)
        if invoice is None or invoice.invoice_date > settlement.settlement_date:
            raise InvalidInputError(
                "select a posted invoice of this counterparty dated on or before the settlement",
                field_name=f"{field}.invoice_id",
            )
        amount = _whole_rial(allocation.amount_irr, f"{field}.amount_irr")
        open_before = invoice.amount - settled.get(invoice.invoice_id, Decimal(0))
        if amount > open_before:
            raise InvalidInputError(
                "the allocation exceeds the invoice's open balance",
                field_name=f"{field}.amount_irr",
            )
        total += amount
        evidence.append(
            {
                "invoice_id": str(invoice.invoice_id),
                "invoice_reference": invoice.reference,
                "invoice_date": invoice.invoice_date.isoformat(),
                "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
                "invoice_irr": money(invoice.amount),
                "open_before_irr": money(open_before),
                "amount_irr": money(amount),
            }
        )
    if total > settlement.amount_irr:
        raise InvalidInputError(
            "allocations exceed the settlement amount", field_name="allocations"
        )
    return evidence, total


def _draft(
    settlement: Settlement,
    mappings: dict[str, _AccountMapping],
    allocated: Decimal,
    advance: Decimal,
) -> DraftInput:
    direction = cast(Direction, settlement.direction)
    counterparty_lines: list[LineInput] = []
    for role, amount in (
        (_INVOICE_ROLE[direction], allocated),
        (_ADVANCE_ROLE[direction], advance),
    ):
        if amount > 0:
            counterparty_lines.append(
                _line(
                    mappings[role].account,
                    _DIRECTION_ROLES[direction][role],
                    amount,
                    detail_type="counterparty",
                    detail_id=settlement.counterparty_id,
                    description=settlement.reference,
                )
            )
    instrument = _line(
        mappings[_INSTRUMENT_ROLES[settlement.instrument_kind]].account,
        _INSTRUMENT_SIDE[direction],
        settlement.amount_irr,
        detail_type=settlement.instrument_kind,
        detail_id=settlement.instrument_id,
        description=settlement.reference,
    )
    label = "دریافت از مشتری" if direction == "receipt" else "پرداخت به تأمین‌کننده"
    lines = (instrument, *counterparty_lines)
    if direction == "payment":
        lines = (*counterparty_lines, instrument)
    return DraftInput(
        settlement.settlement_date,
        settlement.branch_id,
        f"{label} {settlement.reference}",
        lines,
    )


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    settlement_id: uuid.UUID,
    review: PreparationInput,
) -> SettlementRecord:
    access = orders.lock_current_membership(session, access)
    access.require("settlements", "create")
    access.require("journals", "create")
    _lock_settlement(session, access.company_id, settlement_id)
    settlement = _scoped_settlement(session, access, settlement_id)
    evidence_text = required_text(review.evidence, "evidence", maximum=MAX_EVIDENCE_LENGTH)
    _validated_references(session, access, settlement, allow_inactive=False)
    if settlement.branch_id is not None:
        require_branch(session, access, settlement.branch_id, lock=True)
    allocations, allocated = _planned_allocations(
        session, access, settlement, review.allocations
    )
    advance = settlement.amount_irr - allocated
    mappings = _account_mappings(
        session,
        access.company_id,
        cast(Direction, settlement.direction),
        settlement.instrument_kind,
    )
    journals.prepare_settlement(
        session,
        access,
        settlement_id=settlement.id,
        expected_version=review.version,
        draft=_draft(settlement, mappings, allocated, advance),
        operation={
            "policy": _POLICY,
            "source": _source(settlement),
            "evidence": evidence_text,
            "account_mappings": _mapping_evidence(mappings),
            "allocations": allocations,
            "allocated_irr": money(allocated),
            "advance_irr": money(advance),
        },
    )
    return _record(session, access, settlement)


def _operation(record: journals.JournalRecord) -> _Operation:
    operation = record.revision.operation
    if not operation:
        raise ConflictError(
            "settlement journal is missing its review evidence", field_name="version"
        )
    return cast(_Operation, operation)


def post(
    session: Session,
    access: CompanyAccess,
    *,
    settlement_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> SettlementRecord:
    access = orders.lock_current_membership(session, access)
    access.require("settlements", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    _lock_settlement(session, access.company_id, settlement_id)
    settlement = _scoped_settlement(session, access, settlement_id)
    record = journals.settlement_detail(session, access, settlement.id)
    if record is None:
        raise NotFoundError("settlement journal draft not found")
    if record.version != version or record.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return _record(session, access, settlement)

    evidence = _operation(record)
    if evidence["source"] != _source(settlement):
        raise ConflictError("settlement review evidence changed", field_name="version")
    _validated_references(session, access, settlement, allow_inactive=False)
    requested = tuple(
        AllocationInput(uuid.UUID(item["invoice_id"]), item["amount_irr"])
        for item in evidence["allocations"]
    )
    # Recheck each open balance under the invoice lock; a concurrent settlement
    # may have consumed it since the draft was prepared.
    allocations, allocated = _planned_allocations(session, access, settlement, requested)
    if [
        (item["invoice_id"], item["amount_irr"]) for item in allocations
    ] != [(item["invoice_id"], item["amount_irr"]) for item in evidence["allocations"]]:
        raise ConflictError("settlement allocations changed", field_name="version")
    advance = settlement.amount_irr - allocated
    if money(allocated) != evidence["allocated_irr"] or money(advance) != evidence["advance_irr"]:
        raise ConflictError("settlement allocations changed", field_name="version")

    posted = journals.post(
        session,
        access,
        journal_id=record.id,
        version=version,
        approved_digest=approved_digest,
        settlement_id=settlement.id,
    )
    # The ledger takes the fiscal locks before the chart lock. Revalidate the
    # mapping under that lock so a mismatch rolls back the journal and number.
    try:
        mappings = _account_mappings(
            session,
            access.company_id,
            cast(Direction, settlement.direction),
            settlement.instrument_kind,
        )
    except InvalidInputError:
        raise ConflictError(
            "settlement account mapping changed", field_name="version"
        ) from None
    if evidence["account_mappings"] != _mapping_evidence(mappings):
        raise ConflictError("settlement account mapping changed", field_name="version")

    session.add(
        SettlementPosting(
            company_id=access.company_id,
            settlement_id=settlement.id,
            journal_id=posted.id,
            allocated_irr=allocated,
            advance_irr=advance,
        )
    )
    session.flush()
    direction = cast(Direction, settlement.direction)
    session.add_all(
        SettlementAllocation(
            company_id=access.company_id,
            settlement_id=settlement.id,
            position=index + 1,
            sales_invoice_id=uuid.UUID(item["invoice_id"]) if direction == "receipt" else None,
            purchase_invoice_id=uuid.UUID(item["invoice_id"]) if direction == "payment" else None,
            amount_irr=Decimal(item["amount_irr"]),
        )
        for index, item in enumerate(allocations)
    )
    session.flush()
    return _record(session, access, settlement)


# --- Reading -------------------------------------------------------------------------


def _names(
    session: Session, access: CompanyAccess, ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = session.execute(
        select(MasterDataRecord.id, MasterDataRecord.name).where(
            MasterDataRecord.company_id == access.company_id, MasterDataRecord.id.in_(ids)
        )
    )
    return dict(rows.tuples().all())


def _record(
    session: Session, access: CompanyAccess, settlement: Settlement
) -> SettlementRecord:
    names = _names(session, access, {settlement.counterparty_id, settlement.instrument_id})
    journal = (
        journals.settlement_detail(session, access, settlement.id)
        if access.can("journals", "view")
        else None
    )
    operation = _operation(journal) if journal is not None else None
    posting = session.get(SettlementPosting, (access.company_id, settlement.id))
    status: SettlementStatus = (
        "posted" if posting is not None else "draft" if journal is not None else "unprepared"
    )
    return SettlementRecord(
        id=settlement.id,
        direction=cast(Direction, settlement.direction),
        settlement_date=settlement.settlement_date,
        branch_id=settlement.branch_id,
        counterparty_id=settlement.counterparty_id,
        counterparty_name=names.get(settlement.counterparty_id, ""),
        instrument_kind=cast(InstrumentKind, settlement.instrument_kind),
        instrument_id=settlement.instrument_id,
        instrument_name=names.get(settlement.instrument_id, ""),
        amount_irr=money(settlement.amount_irr),
        reference=settlement.reference,
        status=status,
        journal_id=journal.id if journal is not None else None,
        journal_number=journal.journal.number if journal is not None else None,
        version=journal.version if journal is not None else None,
        digest=journal.digest if journal is not None else None,
        evidence=operation["evidence"] if operation is not None else None,
        allocated_irr=operation["allocated_irr"] if operation is not None else None,
        advance_irr=operation["advance_irr"] if operation is not None else None,
        allocations=operation["allocations"] if operation is not None else [],
        entries=tuple(
            EntryRecord(line.account_code, line.account_title, line.side, money(line.amount_irr))
            for line in (journal.lines if journal is not None else ())
        ),
        posted_at=journal.journal.posted_at if journal is not None else None,
        created_at=settlement.created_at,
    )


def get(session: Session, access: CompanyAccess, settlement_id: uuid.UUID) -> SettlementRecord:
    _require_view(access)
    return _record(session, access, _scoped_settlement(session, access, settlement_id))


def list_settlements(
    session: Session, access: CompanyAccess, *, direction: Direction
) -> list[SettlementRecord]:
    _require_view(access)
    _require_counterparty_access(access, direction)
    rows = session.scalars(
        select(Settlement)
        .where(Settlement.company_id == access.company_id, Settlement.direction == direction)
        .order_by(
            Settlement.settlement_date.desc(), Settlement.created_at.desc(), Settlement.id.desc()
        )
    )
    return [
        _record(session, access, settlement)
        for settlement in rows
        if _branch_visible(access, settlement.branch_id)
    ]


def _bucket(days_overdue: int | None) -> str:
    if days_overdue is None:
        return "no_due_date"
    for limit, label in _AGING_BUCKETS:
        if days_overdue <= limit:
            return label
    return "over_90"


def open_items(
    session: Session,
    access: CompanyAccess,
    *,
    direction: Direction,
    as_of: date,
    counterparty_id: uuid.UUID | None = None,
) -> list[OpenItem]:
    """Invoice balances still open at ``as_of``, aged by days past their due date.

    Missing due dates stay unknown and are reported in their own bucket.
    """
    _require_view(access)
    _require_counterparty_access(access, direction)
    invoices = [
        invoice
        for invoice in _invoices(session, access, direction, counterparty_id=counterparty_id)
        if invoice.invoice_date <= as_of
    ]
    column = (
        SettlementAllocation.sales_invoice_id
        if direction == "receipt"
        else SettlementAllocation.purchase_invoice_id
    )
    ids = [invoice.invoice_id for invoice in invoices]
    settled: dict[uuid.UUID, Decimal] = {}
    if ids:
        rows = session.execute(
            select(column, func.sum(SettlementAllocation.amount_irr))
            .join(
                Settlement,
                and_(
                    Settlement.company_id == SettlementAllocation.company_id,
                    Settlement.id == SettlementAllocation.settlement_id,
                ),
            )
            .where(
                SettlementAllocation.company_id == access.company_id,
                column.in_(ids),
                Settlement.settlement_date <= as_of,
            )
            .group_by(column)
        )
        settled = {invoice_id: amount for invoice_id, amount in rows}
    names = _names(session, access, {invoice.counterparty_id for invoice in invoices})
    items: list[OpenItem] = []
    for invoice in invoices:
        paid = settled.get(invoice.invoice_id, Decimal(0))
        remaining = invoice.amount - paid
        if remaining <= 0:
            continue
        overdue = (as_of - invoice.due_date).days if invoice.due_date else None
        items.append(
            OpenItem(
                invoice_id=invoice.invoice_id,
                order_id=invoice.order_id,
                counterparty_id=invoice.counterparty_id,
                counterparty_name=names.get(invoice.counterparty_id, ""),
                invoice_reference=invoice.reference,
                invoice_date=invoice.invoice_date,
                due_date=invoice.due_date,
                amount_irr=money(invoice.amount),
                settled_irr=money(paid),
                open_irr=money(remaining),
                days_overdue=max(overdue, 0) if overdue is not None else None,
                aging_bucket=_bucket(max(overdue, 0) if overdue is not None else None),
            )
        )
    return items


__all__ = [
    "AllocationInput",
    "Direction",
    "InstrumentKind",
    "OpenItem",
    "PreparationInput",
    "SettlementInput",
    "SettlementRecord",
    "create",
    "get",
    "list_settlements",
    "open_items",
    "post",
    "prepare",
]
