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
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Final, Literal, NotRequired, TypedDict, cast

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import currencies, master_data
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.fx_rates import carrying
from didban.fx_rates import service as fx_rates
from didban.fx_settlement import calculate_exchange_difference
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
from didban.persistence.currency_rate_models import CurrencyRateConfirmation
from didban.persistence.journal_models import Journal
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable
from didban.persistence.sales_invoice_models import SalesInvoiceReceivable
from didban.persistence.settlement_models import (
    OpeningInvoice,
    Settlement,
    SettlementAllocation,
    SettlementPosting,
)
from didban.persistence.stage2_models import TradeReturn
from didban.persistence.trade_document_models import TradeDocument
from didban.settlement import opening_invoices
from didban.settlement.invoice_balances import (
    applied_advance,
    credited_amounts,
    invoices_reversed_after,
    settled_amounts,
)
from didban.trade import orders
from didban.treasury import channels, checks

Direction = Literal["receipt", "payment"]
InstrumentKind = Literal["cash_box", "bank_account", "payment_channel", "check"]
SettlementStatus = Literal["unprepared", "draft", "posted", "reversed"]

VALUE_PATTERN: Final = r"^[0-9]{1,24}$"
FX_VALUE_PATTERN: Final = r"^[0-9]{1,20}(\.[0-9]{1,10})?$"
MAX_REFERENCE: Final = 120
MAX_REQUEST_KEY: Final = 200
MAX_EVIDENCE_LENGTH: Final = 240
MAX_ALLOCATIONS: Final = 100
_WHOLE_RIAL = re.compile(VALUE_PATTERN)
_FX_VALUE = re.compile(FX_VALUE_PATTERN)
_INSTRUMENT_ROLES: Final[dict[str, str]] = {
    "cash_box": "cash",
    "bank_account": "bank",
    "payment_channel": "channel_clearing",
}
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
_FX_POLICY: Final = {
    "decision": "D20",
    "reference": "docs/financial-rules.md#foreign-currency-and-revaluation",
    "summary": "Recognize the exchange difference on each allocation at settlement.",
}
_FX_ADVANCE_POLICY: Final = {
    **_FX_POLICY,
    "summary": "Keep the order advance at its payment or receipt rate.",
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
    bank_fee_irr: str | None = None
    currency_code: str | None = None
    original_amount: str | None = None
    settlement_rate_effective_date: date | None = None
    settlement_rate_version: int | None = None
    settlement_rate_irr: str | None = None
    settlement_rate_source: str | None = None
    purchase_order_id: uuid.UUID | None = None
    sales_order_id: uuid.UUID | None = None


@dataclass(frozen=True)
class AllocationInput:
    invoice_id: uuid.UUID
    amount_irr: str
    original_amount: str | None = None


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
    original_amount: NotRequired[str]
    carrying_rate_irr: NotRequired[str]
    settlement_rate_irr: NotRequired[str]
    exchange_difference_irr: NotRequired[str]
    opening_invoice: NotRequired[bool]


class _Operation(TypedDict):
    policy: dict[str, object]
    source: dict[str, str | None]
    evidence: str
    account_mappings: dict[str, dict[str, int | str]]
    allocations: list[_AllocationEvidence]
    allocated_irr: str
    advance_irr: str
    advance_original_amount: NotRequired[str]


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
    purchase_order_id: uuid.UUID | None
    sales_order_id: uuid.UUID | None
    instrument_kind: InstrumentKind
    instrument_id: uuid.UUID
    instrument_name: str
    amount_irr: str
    bank_fee_irr: str | None
    currency_code: str | None
    original_amount: str | None
    settlement_rate_effective_date: date | None
    settlement_rate_version: int | None
    settlement_rate_irr: str | None
    settlement_rate_source: str | None
    rate_confirmed_by: uuid.UUID | None
    rate_confirmed_at: datetime | None
    reference: str
    status: SettlementStatus
    journal_id: uuid.UUID | None
    journal_number: str | None
    reversal_id: uuid.UUID | None
    version: int | None
    digest: str | None
    evidence: str | None
    allocated_irr: str | None
    advance_irr: str | None
    remaining_advance_irr: str | None
    advance_original_amount: str | None
    remaining_advance_original_amount: str | None
    allocations: list[_AllocationEvidence]
    entries: tuple[EntryRecord, ...]
    posted_at: datetime | None
    created_at: datetime
    number: str | None = None


@dataclass(frozen=True)
class OpenItem:
    invoice_id: uuid.UUID
    order_id: uuid.UUID | None
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    counterparty_name: str
    invoice_reference: str
    invoice_date: date
    due_date: date | None
    amount_irr: str
    settled_irr: str
    credited_irr: str
    open_irr: str
    currency_code: str | None
    original_amount: str | None
    open_original_amount: str | None
    carrying_rate_irr: str | None
    days_overdue: int | None
    aging_bucket: str


@dataclass(frozen=True)
class InvoiceBalance:
    branch_id: uuid.UUID | None
    order_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    due_date: date | None
    amount_irr: str
    settled_irr: str
    credited_irr: str
    open_irr: str
    currency_code: str | None
    open_original_amount: str | None


@dataclass(frozen=True)
class _AccountMapping:
    account: ChartAccount
    version: int


def _instrument_role(instrument_kind: str, direction: Direction) -> str:
    if instrument_kind == "check":
        return "notes_receivable" if direction == "receipt" else "notes_payable"
    return _INSTRUMENT_ROLES[instrument_kind]


@dataclass(frozen=True)
class _Invoice:
    invoice_id: uuid.UUID
    order_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    reference: str
    invoice_date: date
    branch_id: uuid.UUID | None
    due_date: date | None
    amount: Decimal
    currency_code: str | None
    original_amount: Decimal | None
    carrying_rate_irr: Decimal | None
    opening_on: date | None = None
    revalued_on: date | None = None


# --- Shared checks -------------------------------------------------------------


def _whole_rial(raw: str, field_name: str, *, positive: bool = True) -> Decimal:
    if not isinstance(raw, str) or not _WHOLE_RIAL.fullmatch(raw):
        raise InvalidInputError("enter a whole rial amount", field_name=field_name)
    value = Decimal(raw)
    if positive and value <= 0:
        raise InvalidInputError("the amount must be positive", field_name=field_name)
    return value


def _fx_value(raw: str | None, field_name: str) -> Decimal:
    if raw is None or not _FX_VALUE.fullmatch(raw) or Decimal(raw) <= 0:
        raise InvalidInputError(
            "enter a positive amount with up to 10 decimal places", field_name=field_name
        )
    return Decimal(raw)


def _convert(amount: Decimal, rate: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = 65
        return amount * rate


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


def lock_settlement(session: Session, company_id: uuid.UUID, settlement_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.settlement:{company_id}:{settlement_id}"},
    )


def _invoices(
    session: Session,
    access: CompanyAccess,
    direction: Direction,
    *,
    counterparty_id: uuid.UUID | None = None,
    branch_id: uuid.UUID | None = None,
    invoice_ids: Sequence[uuid.UUID] | None = None,
    as_of: date | None = None,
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
    if branch_id is not None:
        query = query.where(TradeDocument.branch_id == branch_id)
    if invoice_ids is not None:
        query = query.where(model.invoice_id.in_(invoice_ids))
    trading = [
        _Invoice(
            invoice_id=row.invoice_id,
            order_id=row.order_id,
            counterparty_id=party_id,
            reference=row.invoice_reference,
            invoice_date=invoice_date,
            branch_id=branch_id,
            due_date=row.due_date,
            amount=row.amount_irr,
            currency_code=row.currency_code,
            original_amount=row.original_amount,
            carrying_rate_irr=row.carrying_rate_irr,
        )
        for row, party_id, invoice_date, branch_id in session.execute(query)
        if _branch_visible(access, branch_id)
    ]
    opening_query = select(OpeningInvoice).where(
        OpeningInvoice.company_id == access.company_id, OpeningInvoice.direction == direction,
        opening_invoices.active(as_of),
    )
    if counterparty_id is not None:
        opening_query = opening_query.where(OpeningInvoice.counterparty_id == counterparty_id)
    if branch_id is not None:
        opening_query = opening_query.where(OpeningInvoice.branch_id == branch_id)
    if invoice_ids is not None:
        opening_query = opening_query.where(OpeningInvoice.id.in_(invoice_ids))
    migrated = [
        _Invoice(
            invoice_id=row.id, order_id=None, counterparty_id=row.counterparty_id,
            reference=row.invoice_reference, invoice_date=row.invoice_date,
            branch_id=row.branch_id, due_date=row.due_date, amount=row.amount_irr,
            currency_code=row.currency_code, original_amount=row.original_amount,
            carrying_rate_irr=row.carrying_rate_irr,
            opening_on=row.recognized_on,
        )
        for row in session.scalars(opening_query) if _branch_visible(access, row.branch_id)
    ]
    sources = [*trading, *migrated]
    revalued = carrying.changes(
        session, access.company_id, {row.invoice_id for row in sources if row.currency_code}, as_of,
    )
    with localcontext(prec=65):
        sources = [
            replace(row, amount=row.amount + change.delta_irr, carrying_rate_irr=change.rate_irr,
                    revalued_on=change.day)
            if (change := revalued.get(row.invoice_id)) is not None else row
            for row in sources
        ]
    return sorted(sources, key=lambda row: (row.invoice_date, row.invoice_id))


def _account_mappings(
    session: Session,
    company_id: uuid.UUID,
    direction: Direction,
    instrument_kind: str,
    *,
    is_fx: bool = False,
    has_bank_fee: bool = False,
    channel_account: ChartAccount | None = None,
) -> dict[str, _AccountMapping]:
    instrument_role = _instrument_role(instrument_kind, direction)
    sides: dict[str, Side] = {
        instrument_role: _INSTRUMENT_SIDE[direction],
        **_DIRECTION_ROLES[direction],
    }
    if has_bank_fee:
        sides["bank_fees"] = "debit"
    if is_fx:
        sides.update({"fx_gain": "credit", "fx_loss": "debit"})
    if channel_account is not None:
        del sides["channel_clearing"]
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
    if channel_account is not None:
        mappings["channel_clearing"] = _AccountMapping(channel_account, channel_account.version)
    instrument_details = (
        {"counterparty", "bank_account"}
        if instrument_kind == "check" and direction == "payment"
        else {"counterparty"}
        if instrument_kind == "check"
        else {instrument_kind}
    )
    checks = [
        (
            instrument_role,
            "credit" if instrument_role == "notes_payable" else "debit",
            instrument_details,
        ),
        (
            _INVOICE_ROLE[direction],
            "debit" if direction == "receipt" else "credit",
            {"counterparty"},
        ),
        (
            _ADVANCE_ROLE[direction],
            "credit" if direction == "receipt" else "debit",
            {"counterparty"},
        ),
    ]
    if has_bank_fee:
        checks.append(("bank_fees", "debit", {"bank_account"}))
    if is_fx:
        checks.extend([("fx_gain", "credit", set()), ("fx_loss", "debit", set())])
    for role, normal, allowed_details in checks:
        account = mappings[role].account
        if (
            not account.is_active
            or account.level != "subsidiary"
            or account.normal_balance != normal
            or account.code.startswith("9")
            or (account.detail1_required and account.detail1_type not in allowed_details)
            or (account.detail2_required and account.detail2_type not in allowed_details)
            or (
                instrument_kind == "check"
                and role == instrument_role
                and "counterparty" not in (account.detail1_type, account.detail2_type)
            )
        ):
            raise InvalidInputError(
                "settlement roles require active accounts with supported details",
                field_name="account_mapping",
            )
    return mappings


def _settlement_mappings(
    session: Session, access: CompanyAccess, settlement: Settlement
) -> dict[str, _AccountMapping]:
    account = None
    if settlement.instrument_kind == "payment_channel":
        instrument = channels.get(session, access, settlement.instrument_id)
        chart.lock_chart(session, access.company_id, for_posting=True)
        account = channels.clearing_account(session, access, instrument.clearing_account_id)
    return _account_mappings(
        session,
        access.company_id,
        cast(Direction, settlement.direction),
        settlement.instrument_kind,
        is_fx=settlement.currency_code is not None,
        has_bank_fee=bool(settlement.bank_fee_irr),
        channel_account=account,
    )


def _mapping_evidence(
    mappings: dict[str, _AccountMapping],
) -> dict[str, dict[str, int | str]]:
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


def _source(
    settlement: Settlement, confirmation: CurrencyRateConfirmation | None
) -> dict[str, str | None]:
    result = {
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
    if settlement.bank_fee_irr is not None:
        result["bank_fee_irr"] = money(settlement.bank_fee_irr)
    if settlement.purchase_order_id is not None:
        result["purchase_order_id"] = str(settlement.purchase_order_id)
    if settlement.sales_order_id is not None:
        result["sales_order_id"] = str(settlement.sales_order_id)
    if settlement.currency_code is not None:
        result.update(
            currency_code=settlement.currency_code,
            original_amount=money(settlement.original_amount),
            settlement_rate_irr=money(settlement.settlement_rate_irr),
            settlement_rate_effective_date=settlement.settlement_rate_effective_date.isoformat(),
            settlement_rate_version=str(settlement.settlement_rate_version),
            settlement_rate_source=settlement.settlement_rate_source,
        )
    result.update(fx_rates.confirmation_evidence(confirmation))
    return result


def _validate_rate(
    session: Session, settlement: Settlement, *, require_confirmation: bool
) -> CurrencyRateConfirmation | None:
    if settlement.currency_code is None:
        return None
    rate = fx_rates.require_stored_rate(
        session, settlement.company_id, settlement.currency_code,
        settlement.settlement_rate_effective_date, settlement.settlement_rate_version,
        rate_irr=settlement.settlement_rate_irr, source=settlement.settlement_rate_source,
        target_date=settlement.settlement_date, field_name="settlement_rate_version",
    )
    if not require_confirmation:
        return None
    return fx_rates.rate_confirmation(
        session, rate, settlement.settlement_date, field_name="settlement_rate_version"
    )


def _require_counterparty_access(access: CompanyAccess, direction: Direction) -> None:
    module = _COUNTERPARTY_MODULE.get(direction)
    if module is None:
        raise InvalidInputError("unknown settlement direction", field_name="direction")
    access.require(module, "view")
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
    if settlement.instrument_kind == "check":
        access.require("treasury", "view")
        check = checks.require_available(session, access, settlement)
        bank_id = checks.bank(session, access, check)
        if bank_id is not None:
            master_data.require_reference(
                session,
                access,
                record_id=bank_id,
                kind="bank_account",
                field_name="instrument_id",
                branch_id=settlement.branch_id,
                allow_inactive=allow_inactive,
            )
        return counterparty.name, check.reference
    if settlement.instrument_kind == "payment_channel":
        access.require("treasury", "view")
        channel = channels.get(session, access, settlement.instrument_id)
        if channel.branch_id != settlement.branch_id or settlement.direction != "receipt":
            raise InvalidInputError(
                "use the payment channel for a customer receipt in its own branch",
                field_name="instrument_id",
            )
        if settlement.currency_code not in (None, "IRR"):
            raise InvalidInputError("use a rial channel receipt", field_name="currency_code")
        return counterparty.name, channel.name
    instrument = master_data.require_reference(
        session,
        access,
        record_id=settlement.instrument_id,
        kind=settlement.instrument_kind,
        field_name="instrument_id",
        branch_id=settlement.branch_id,
        allow_inactive=allow_inactive,
    )
    if instrument.currency_code != (settlement.currency_code or "IRR"):
        raise InvalidInputError(
            "select a cash box or bank account in the settlement currency",
            field_name="instrument_id",
        )
    return counterparty.name, instrument.name


def scoped_settlement(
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


def _bank_fee(values: SettlementInput, amount: Decimal, currency: str | None) -> Decimal | None:
    if values.bank_fee_irr is None:
        return None
    fee = _whole_rial(values.bank_fee_irr, "bank_fee_irr", positive=False)
    if values.instrument_kind != "bank_account" or currency is not None:
        raise InvalidInputError("bank fees require a rial bank account", field_name="bank_fee_irr")
    if values.direction == "receipt" and fee >= amount:
        raise InvalidInputError(
            "bank fee must be less than the receipt", field_name="bank_fee_irr"
        )
    if values.direction == "payment" and amount + fee >= Decimal("1e24"):
        raise InvalidInputError(
            "payment including bank fee exceeds the limit", field_name="bank_fee_irr"
        )
    return fee


def create(
    session: Session, access: CompanyAccess, *, request_key: str, values: SettlementInput,
    importing: bool = False,
) -> SettlementRecord:
    access = orders.lock_current_membership(session, access)
    access.require("settlements", "create")
    _require_counterparty_access(access, values.direction)
    if values.instrument_kind not in _INSTRUMENT_ROLES and values.instrument_kind != "check":
        raise InvalidInputError("unknown payment instrument", field_name="instrument_kind")
    if values.instrument_kind in {"payment_channel", "check"}:
        access.require("treasury", "create")
    if not _branch_visible(access, values.branch_id):
        raise PermissionDeniedError(
            "settlement is outside your branch scope", field_name="branch_id"
        )
    key = required_text(request_key, "idempotency_key", maximum=MAX_REQUEST_KEY)
    if key.startswith("system:workbook:") and not importing:
        raise InvalidInputError("reserved request identity", field_name="idempotency_key")
    amount = _whole_rial(values.amount_irr, "amount_irr")
    reference = required_text(values.reference, "reference", maximum=MAX_REFERENCE)
    currency = currencies.currency_code(values.currency_code) if values.currency_code else None
    currency = None if currency == "IRR" else currency
    bank_fee = _bank_fee(values, amount, currency)
    original = rate = None
    fx_identity = ()
    if currency is not None:
        if values.instrument_kind not in {"cash_box", "bank_account"}:
            raise InvalidInputError(
                "select a foreign-currency cash box or bank account", field_name="instrument_kind"
            )
        original = _fx_value(values.original_amount, "original_amount")
        rate = _fx_value(values.settlement_rate_irr, "settlement_rate_irr")
        if _convert(original, rate) != amount:
            raise InvalidInputError(
                "the rial amount must equal the original amount at the settlement rate",
                field_name="amount_irr",
            )
        fx_identity = (
            currency,
            money(original),
            money(rate),
            values.settlement_rate_effective_date,
            values.settlement_rate_version,
            values.settlement_rate_source,
        )
    elif any(
        value is not None
        for value in (
            values.original_amount,
            values.settlement_rate_irr,
            values.settlement_rate_effective_date,
            values.settlement_rate_version,
            values.settlement_rate_source,
        )
    ):
        raise InvalidInputError(
            "rate evidence requires foreign currency", field_name="currency_code"
        )
    identity = (
        values.direction,
        values.settlement_date,
        values.branch_id,
        values.counterparty_id,
        values.instrument_kind,
        values.instrument_id,
        money(amount),
        reference,
    )
    order_id = values.purchase_order_id or values.sales_order_id
    scope = (order_id,) if order_id is not None else ()
    if order_id is not None:
        _validate_linked_order(session, access, values, order_id)
    # Preserve the request identity of settlements created before the optional fee.
    fee_identity = (money(bank_fee),) if bank_fee is not None else ()
    request_digest = digest(identity + scope + fx_identity + fee_identity)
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
        purchase_order_id=values.purchase_order_id,
        sales_order_id=values.sales_order_id,
        instrument_kind=values.instrument_kind,
        instrument_id=values.instrument_id,
        amount_irr=amount,
        bank_fee_irr=bank_fee,
        currency_code=currency,
        original_amount=original,
        settlement_rate_irr=rate,
        settlement_rate_effective_date=values.settlement_rate_effective_date,
        settlement_rate_version=values.settlement_rate_version,
        settlement_rate_source=values.settlement_rate_source,
        reference=reference,
        request_key=key,
        request_digest=request_digest,
        created_by=access.actor.user_id,
    )
    _validated_references(session, access, settlement, allow_inactive=False)
    _validate_rate(session, settlement, require_confirmation=False)
    session.add(settlement)
    session.flush()
    return _record(session, access, settlement)


def _validate_linked_order(
    session: Session,
    access: CompanyAccess,
    values: SettlementInput,
    order_id: uuid.UUID,
) -> None:
    is_receipt = values.direction == "receipt"
    field = "sales_order_id" if is_receipt else "purchase_order_id"
    wrong_order = values.purchase_order_id if is_receipt else values.sales_order_id
    if (
        wrong_order is not None
        or values.instrument_kind not in {"cash_box", "bank_account"}
    ):
        raise InvalidInputError(
            "link a cash or bank settlement to its order", field_name=field
        )
    order = orders.get_order(
        session,
        access,
        kind="sale" if is_receipt else "purchase",
        order_id=order_id,
    )
    if (
        order.counterparty_id != values.counterparty_id
        or order.branch_id != values.branch_id
        or order.order_date > values.settlement_date
    ):
        raise InvalidInputError(
            "select an order of the same counterparty and branch by the settlement date",
            field_name=field,
        )


# --- Preparation and approval ----------------------------------------------------


def _open_original_amount(
    invoice: _Invoice, paid_irr: Decimal, paid_original: Decimal, credit_irr: Decimal,
    credit_original: Decimal,
) -> Decimal | None:
    if (
        invoice.original_amount is None
        or invoice.carrying_rate_irr is None
    ):
        return None
    with localcontext() as context:
        context.prec = 65
        remaining = invoice.original_amount - paid_original - credit_original
        return (
            remaining
            if remaining * invoice.carrying_rate_irr == invoice.amount - paid_irr - credit_irr
            else None
        )


def _fx_allocation(
    settlement: Settlement,
    invoice: _Invoice,
    allocation: AllocationInput,
    amount: Decimal,
    open_original: Decimal | None,
    field: str,
) -> dict[str, str]:
    original_amount = _fx_value(allocation.original_amount, f"{field}.original_amount")
    if open_original is None or original_amount > open_original:
        raise InvalidInputError(
            "the invoice must have a verified open balance covering the allocation in its currency",
            field_name=f"{field}.original_amount",
        )
    exchange = calculate_exchange_difference(
        original_amount=original_amount,
        carrying_rate_irr=invoice.carrying_rate_irr,
        settlement_rate_irr=settlement.settlement_rate_irr,
        direction=cast(Direction, settlement.direction),
    )
    if exchange.carrying_irr != amount:
        raise InvalidInputError(
            "the rial allocation must equal the original amount at the carrying rate",
            field_name=f"{field}.amount_irr",
        )
    if exchange.settlement_irr != exchange.settlement_irr.to_integral_value():
        raise InvalidInputError(
            "the allocation at the settlement rate must be a whole rial amount",
            field_name=f"{field}.original_amount",
        )
    return {
        "original_amount": money(original_amount),
        "carrying_rate_irr": money(exchange.carrying_rate_irr),
        "settlement_rate_irr": money(exchange.settlement_rate_irr),
        "exchange_difference_irr": money(
            exchange.difference_irr.copy_negate()
            if exchange.kind == "loss"
            else exchange.difference_irr
        ),
    }


def _allocation_invoice(settlement: Settlement, invoice: _Invoice | None, field: str) -> _Invoice:
    if invoice is None or (invoice.opening_on or invoice.invoice_date) > settlement.settlement_date:
        raise InvalidInputError(
            "select a posted invoice of this counterparty dated on or before the settlement",
            field_name=f"{field}.invoice_id",
        )
    if (invoice.currency_code or "IRR") != (settlement.currency_code or "IRR"):
        raise InvalidInputError(
            "select an invoice in the settlement currency", field_name=f"{field}.invoice_id"
        )
    if invoice.revalued_on is not None and settlement.settlement_date <= invoice.revalued_on:
        raise ConflictError(
            "settlement date must follow the posted revaluation", field_name="settlement_date",
        )
    if settlement.linked_order_id is not None and invoice.order_id != settlement.linked_order_id:
        raise InvalidInputError(
            "select an invoice of the linked order", field_name=f"{field}.invoice_id"
        )
    if invoice.opening_on is not None and invoice.branch_id != settlement.branch_id:
        raise InvalidInputError(
            "select an opening invoice in the same branch", field_name=f"{field}.invoice_id"
        )
    return invoice


def _planned_allocations(
    session: Session,
    access: CompanyAccess,
    settlement: Settlement,
    requested: Sequence[AllocationInput],
) -> tuple[list[_AllocationEvidence], Decimal, Decimal, Decimal | None]:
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
    settled = settled_amounts(session, access.company_id, ids, direction=direction)
    is_fx = settlement.currency_code is not None
    settled_original = (
        settled_amounts(
            session, access.company_id, ids, direction=direction, original_currency=True
        )
        if is_fx
        else {}
    )
    reversed_later = invoices_reversed_after(
        session, access.company_id, ids, direction=direction, cutoff=settlement.settlement_date
    )
    credited = credited_amounts(session, access.company_id, ids, direction=direction)
    credited_original = credited_amounts(
        session, access.company_id, ids, direction=direction, original_currency=True,
    ) if is_fx else {}
    evidence: list[_AllocationEvidence] = []
    total = Decimal(0)
    for index, allocation in enumerate(requested):
        field = f"allocations.{index}"
        invoice = _allocation_invoice(settlement, invoices.get(allocation.invoice_id), field)
        if invoice.invoice_id in reversed_later:
            raise InvalidInputError(
                "allocation date precedes an invoice settlement reversal",
                field_name=f"{field}.invoice_id",
            )
        amount = _whole_rial(allocation.amount_irr, f"{field}.amount_irr")
        paid = settled.get(invoice.invoice_id, Decimal(0))
        credit = credited.get(invoice.invoice_id, Decimal(0))
        open_before = invoice.amount - paid - credit
        if amount > open_before:
            raise InvalidInputError(
                "the allocation exceeds the invoice's open balance",
                field_name=f"{field}.amount_irr",
            )
        total += amount
        item: _AllocationEvidence = {
            "invoice_id": str(invoice.invoice_id),
            "invoice_reference": invoice.reference,
            "invoice_date": invoice.invoice_date.isoformat(),
            "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
            "invoice_irr": money(invoice.amount),
            "open_before_irr": money(open_before),
            "amount_irr": money(amount),
        }
        if invoice.opening_on is not None:
            item["opening_invoice"] = True
        if is_fx:
            original_open = _open_original_amount(
                invoice, paid, settled_original.get(invoice.invoice_id, Decimal(0)), credit,
                credited_original.get(invoice.invoice_id, Decimal(0)),
            )
            item.update(
                _fx_allocation(settlement, invoice, allocation, amount, original_open, field)
            )
        elif allocation.original_amount is not None:
            raise InvalidInputError(
                "original amount requires a foreign-currency allocation",
                field_name=f"{field}.original_amount",
            )
        evidence.append(item)
    advance, advance_original = _planned_advance(settlement, evidence, total)
    return evidence, total, advance, advance_original


def _planned_advance(
    settlement: Settlement, evidence: list[_AllocationEvidence], total: Decimal,
) -> tuple[Decimal, Decimal | None]:
    if settlement.currency_code is not None:
        with localcontext() as context:
            context.prec = 65
            original_total = sum(
                (Decimal(item["original_amount"]) for item in evidence), Decimal(0)
            )
            advance_original = settlement.original_amount - original_total
        if (
            advance_original < 0 or total >= Decimal("1e24")
            or (advance_original and settlement.linked_order_id is None)
        ):
            raise InvalidInputError(
                "allocate the original amount or link the advance to its order",
                field_name="allocations",
            )
        advance = _convert(advance_original, settlement.settlement_rate_irr)
        if advance != advance.to_integral_value():
            raise InvalidInputError(
                "the advance at the historical rate must be a whole rial amount",
                field_name="allocations",
            )
        return Decimal(int(advance)), advance_original
    if total > settlement.amount_irr:
        raise InvalidInputError(
            "allocations exceed the settlement amount", field_name="allocations"
        )
    return settlement.amount_irr - total, None


def _draft(
    settlement: Settlement,
    mappings: dict[str, _AccountMapping],
    allocated: Decimal,
    advance: Decimal,
    check_bank_id: uuid.UUID | None = None,
    *,
    allocations: Sequence[_AllocationEvidence],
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
    instrument_account = mappings[_instrument_role(settlement.instrument_kind, direction)].account
    is_check = settlement.instrument_kind == "check"
    instrument_amount = settlement.amount_irr
    if settlement.bank_fee_irr:
        fee = settlement.bank_fee_irr
        instrument_amount += -fee if direction == "receipt" else fee
        counterparty_lines.append(
            _line(
                mappings["bank_fees"].account,
                "debit",
                fee,
                detail_type="bank_account",
                detail_id=settlement.instrument_id,
                description=f"کارمزد بانکی · {settlement.reference}",
            )
        )
    instrument = _line(
        instrument_account,
        _INSTRUMENT_SIDE[direction],
        instrument_amount,
        detail_type="counterparty" if is_check else settlement.instrument_kind,
        detail_id=settlement.counterparty_id if is_check else settlement.instrument_id,
        description=settlement.reference,
    )
    if check_bank_id is not None:
        instrument = replace(
            instrument,
            detail1_id=check_bank_id
            if instrument_account.detail1_type == "bank_account"
            else instrument.detail1_id,
            detail2_id=check_bank_id
            if instrument_account.detail2_type == "bank_account"
            else instrument.detail2_id,
        )
    label = "دریافت از مشتری" if direction == "receipt" else "پرداخت به تأمین‌کننده"
    lines = (instrument, *counterparty_lines)
    if direction == "payment":
        lines = (*counterparty_lines, instrument)
    if settlement.currency_code is not None:
        gains = losses = Decimal(0)
        for allocation in allocations:
            change = Decimal(allocation["exchange_difference_irr"])
            gains += max(change, Decimal(0))
            losses += max(-change, Decimal(0))
        lines += tuple(
            LineInput(
                account_id=mappings[role].account.id,
                side=side,
                amount=money(value),
                unit="rial",
                description=settlement.reference,
            )
            for role, side, value in (("fx_gain", "credit", gains), ("fx_loss", "debit", losses))
            if value
        )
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
    lock_settlement(session, access.company_id, settlement_id)
    settlement = scoped_settlement(session, access, settlement_id)
    evidence_text = required_text(review.evidence, "evidence", maximum=MAX_EVIDENCE_LENGTH)
    _validated_references(session, access, settlement, allow_inactive=False)
    confirmation = _validate_rate(session, settlement, require_confirmation=True)
    if settlement.branch_id is not None:
        require_branch(session, access, settlement.branch_id, lock=True)
    allocations, allocated, advance, advance_original = _planned_allocations(
        session, access, settlement, review.allocations,
    )
    bank_id = None
    if settlement.instrument_kind in {"payment_channel", "check"}:
        access.require("treasury", "create")
    if settlement.instrument_kind == "check":
        bank_id = checks.bank(
            session, access, checks.get_row(session, access, settlement.instrument_id)
        )
    mappings = _settlement_mappings(session, access, settlement)
    journals.prepare_settlement(
        session,
        access,
        settlement_id=settlement.id,
        expected_version=review.version,
        draft=_draft(settlement, mappings, allocated, advance, bank_id, allocations=allocations),
        operation={
            "policy": _FX_ADVANCE_POLICY if advance_original else (
                _POLICY if settlement.currency_code is None else _FX_POLICY
            ),
            "source": _source(settlement, confirmation),
            "evidence": evidence_text,
            "account_mappings": _mapping_evidence(mappings),
            "allocations": allocations,
            "allocated_irr": money(allocated),
            "advance_irr": money(advance),
            **({"advance_original_amount": money(advance_original)} if advance_original else {}),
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
    lock_settlement(session, access.company_id, settlement_id)
    settlement = scoped_settlement(session, access, settlement_id)
    if settlement.instrument_kind == "payment_channel":
        access.require("treasury", "approve")
        channels.lock(session, access.company_id, settlement.instrument_id)
    if settlement.instrument_kind == "check":
        access.require("treasury", "approve")
        checks.lock(session, access.company_id, settlement.instrument_id)
    record = journals.settlement_detail(session, access, settlement.id)
    if record is None:
        raise NotFoundError("settlement journal draft not found")
    if record.version != version or record.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return _record(session, access, settlement)

    evidence = _operation(record)
    confirmation = _validate_rate(session, settlement, require_confirmation=True)
    if evidence["source"] != _source(settlement, confirmation):
        raise ConflictError("settlement review evidence changed", field_name="version")
    _validated_references(session, access, settlement, allow_inactive=False)
    requested = tuple(
        AllocationInput(
            uuid.UUID(item["invoice_id"]), item["amount_irr"], item.get("original_amount")
        )
        for item in evidence["allocations"]
    )
    # Recheck each open balance under the invoice lock; a concurrent settlement
    # may have consumed it since the draft was prepared.
    allocations, allocated, advance, advance_original = _planned_allocations(
        session, access, settlement, requested,
    )
    if settlement.currency_code is not None and allocations != evidence["allocations"]:
        raise ConflictError("settlement allocations changed", field_name="version")
    if (
        money(allocated) != evidence["allocated_irr"] or money(advance) != evidence["advance_irr"]
        or (money(advance_original) if advance_original else None)
        != evidence.get("advance_original_amount")
    ):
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
        mappings = _settlement_mappings(session, access, settlement)
    except InvalidInputError:
        raise ConflictError("settlement account mapping changed", field_name="version") from None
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
            sales_invoice_id=uuid.UUID(item["invoice_id"])
            if direction == "receipt" and not item.get("opening_invoice") else None,
            purchase_invoice_id=uuid.UUID(item["invoice_id"])
            if direction == "payment" and not item.get("opening_invoice") else None,
            opening_invoice_id=(
                uuid.UUID(item["invoice_id"]) if item.get("opening_invoice") else None
            ),
            amount_irr=Decimal(item["amount_irr"]),
            original_amount=Decimal(item["original_amount"])
            if "original_amount" in item
            else None,
            carrying_rate_irr=(
                Decimal(item["carrying_rate_irr"]) if "carrying_rate_irr" in item else None
            ),
            settlement_rate_irr=(
                Decimal(item["settlement_rate_irr"]) if "settlement_rate_irr" in item else None
            ),
            exchange_difference_irr=(
                Decimal(item["exchange_difference_irr"])
                if "exchange_difference_irr" in item
                else None
            ),
        )
        for index, item in enumerate(allocations)
    )
    session.flush()
    if settlement.instrument_kind == "payment_channel":
        channels.record_customer_receipt(
            session,
            access,
            settlement.instrument_id,
            channels.ReceiptInput(posted.id, posted.version, 1, settlement.reference),
        )
    return _record(session, access, settlement)


# --- Reading -------------------------------------------------------------------------


def _reversible_settlement(
    session: Session,
    access: CompanyAccess,
    direction: Direction,
    settlement_id: uuid.UUID,
) -> tuple[Settlement, SettlementPosting]:
    _require_view(access)
    settlement = scoped_settlement(session, access, settlement_id)
    if settlement.direction != direction:
        raise NotFoundError("settlement not found")
    posting = session.get(SettlementPosting, (access.company_id, settlement.id))
    if posting is None:
        raise ConflictError("only a posted settlement can be reversed")
    if settlement.linked_order_id is not None and applied_advance(
        session, access.company_id, settlement.id
    ):
        raise ConflictError("the settlement has an applied advance")
    allowed_instruments = (
        {"cash_box", "check"} if settlement.currency_code in (None, "IRR")
        else {"cash_box", "bank_account"}
    )
    if settlement.instrument_kind not in allowed_instruments:
        raise InvalidInputError(
            "select a reversible cash, check or foreign bank settlement",
            field_name="instrument_kind",
        )
    return settlement, posting


def _lock_reversal_invoices(
    session: Session, access: CompanyAccess, settlement: Settlement
) -> None:
    if settlement.instrument_kind == "check":
        checks.lock(session, access.company_id, settlement.instrument_id)
        check = checks.get_row(session, access, settlement.instrument_id)
        if checks.stages(session, check):
            raise ConflictError("reverse the active bank stages before returning the check")
    allocation = SettlementAllocation
    target = func.coalesce(
        allocation.sales_invoice_id, allocation.purchase_invoice_id, allocation.opening_invoice_id,
    )
    ids = list(
        session.scalars(
            select(target)
            .where(
                allocation.company_id == settlement.company_id,
                allocation.settlement_id == settlement.id,
            )
            .order_by(target)
        )
    )
    if not ids:
        return
    visible = _invoices(
        session,
        access,
        cast(Direction, settlement.direction),
        counterparty_id=settlement.counterparty_id,
        invoice_ids=ids,
    )
    if len(visible) != len(ids):
        raise PermissionDeniedError("reversal requires access to every allocated invoice")
    for invoice_id in ids:
        lock_invoice(session, settlement.company_id, invoice_id)
    if settlement.currency_code is not None and any(
        row.day >= settlement.settlement_date
        for row in carrying.changes(session, settlement.company_id, set(ids), None).values()
    ):
        raise ConflictError(
            "reverse the later invoice revaluation before reversing this settlement"
        )
    if session.scalar(
        select(
            select(TradeReturn.id)
            .where(
                TradeReturn.company_id == settlement.company_id,
                TradeReturn.status == "posted",
                TradeReturn.document_date >= settlement.settlement_date,
                or_(
                    TradeReturn.source_invoice_id.in_(ids),
                    TradeReturn.source_purchase_invoice_id.in_(ids),
                ),
            )
            .exists()
        )
    ):
        raise ConflictError("a posted return depends on the original settlement")


def prepare_reversal(
    session: Session,
    access: CompanyAccess,
    *,
    direction: Direction,
    settlement_id: uuid.UUID,
    document_date: date,
    reason: str,
    request_key: str,
) -> journals.JournalRecord:
    access = orders.lock_current_membership(session, access)
    access.require("settlements", "create")
    lock_settlement(session, access.company_id, settlement_id)
    settlement, posting = _reversible_settlement(session, access, direction, settlement_id)
    if settlement.instrument_kind == "check":
        access.require("treasury", "create")
        checks.lock(session, access.company_id, settlement.instrument_id)
    key = required_text(request_key, "idempotency_key", maximum=MAX_REQUEST_KEY)
    clean_reason = required_text(reason, "reason", maximum=MAX_EVIDENCE_LENGTH)
    reversal = journals.prepare_settlement_reversal(
        session,
        access,
        settlement_id=settlement.id,
        original_id=posting.journal_id,
        document_date=document_date,
        reason=clean_reason,
        request_key=key,
    )
    if reversal.journal.posted_at is None:
        _lock_reversal_invoices(session, access, settlement)
    return reversal


def get_reversal(
    session: Session,
    access: CompanyAccess,
    *,
    direction: Direction,
    settlement_id: uuid.UUID,
    reversal_id: uuid.UUID,
) -> journals.JournalRecord:
    _, posting = _reversible_settlement(session, access, direction, settlement_id)
    reversal = journals.journal_detail(session, access, reversal_id)
    if reversal.journal.reverses_id != posting.journal_id:
        raise NotFoundError("reversal does not belong to this settlement")
    return reversal


def post_reversal(
    session: Session,
    access: CompanyAccess,
    *,
    direction: Direction,
    settlement_id: uuid.UUID,
    reversal_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> journals.JournalRecord:
    access = orders.lock_current_membership(session, access)
    access.require("settlements", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    lock_settlement(session, access.company_id, settlement_id)
    settlement, posting = _reversible_settlement(session, access, direction, settlement_id)
    if settlement.instrument_kind == "check":
        access.require("treasury", "approve")
        checks.lock(session, access.company_id, settlement.instrument_id)
    reversal = journals.journal_detail(session, access, reversal_id)
    if reversal.journal.reverses_id != posting.journal_id:
        raise NotFoundError("reversal does not belong to this settlement")
    if reversal.version != version or reversal.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if reversal.journal.posted_at is None:
        _lock_reversal_invoices(session, access, settlement)
    return journals.post(
        session,
        access,
        journal_id=reversal.id,
        version=version,
        approved_digest=approved_digest,
        settlement_reversal_id=settlement.id,
    )


def _names(session: Session, access: CompanyAccess, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = session.execute(
        select(MasterDataRecord.id, MasterDataRecord.name).where(
            MasterDataRecord.company_id == access.company_id, MasterDataRecord.id.in_(ids)
        )
    )
    return dict(rows.tuples().all())


def _record(session: Session, access: CompanyAccess, settlement: Settlement) -> SettlementRecord:
    names = _names(session, access, {settlement.counterparty_id, settlement.instrument_id})
    if settlement.instrument_kind == "payment_channel" and access.can("treasury", "view"):
        instrument = channels.get(session, access, settlement.instrument_id)
        names[settlement.instrument_id] = instrument.name
    if settlement.instrument_kind == "check" and access.can("treasury", "view"):
        names[settlement.instrument_id] = checks.get_row(
            session, access, settlement.instrument_id
        ).reference
    journal = (
        journals.settlement_detail(session, access, settlement.id)
        if access.can("journals", "view")
        else None
    )
    operation = _operation(journal) if journal is not None else None
    source = operation["source"] if operation is not None else {}
    confirmed_by = source.get("rate_confirmed_by")
    confirmed_at = source.get("rate_confirmed_at")
    posting = session.get(SettlementPosting, (access.company_id, settlement.id))
    reversal_id = None
    remaining_advance = None
    original_advance = operation.get("advance_original_amount") if operation else None
    remaining_original = None
    if posting is not None:
        reversal_id = session.scalar(
            select(Journal.id).where(
                Journal.company_id == access.company_id,
                Journal.reverses_id == posting.journal_id,
                Journal.posted_at.is_not(None),
            )
        )
        status: SettlementStatus = "reversed" if reversal_id is not None else "posted"
        if journal is not None and settlement.linked_order_id is not None:
            remaining = (
                0
                if reversal_id is not None
                else posting.advance_irr
                - applied_advance(session, access.company_id, settlement.id)
            )
            remaining_advance = money(remaining)
            if original_advance is not None:
                with localcontext(prec=65):
                    remaining_original = money(remaining / settlement.settlement_rate_irr)
    else:
        status = "draft" if journal is not None else "unprepared"
    return SettlementRecord(
        id=settlement.id,
        number=numbering.document_number(
            session, access.company_id,
            "customer_receipt" if settlement.direction == "receipt" else "supplier_payment",
            settlement.id,
        ),
        direction=cast(Direction, settlement.direction),
        settlement_date=settlement.settlement_date,
        branch_id=settlement.branch_id,
        counterparty_id=settlement.counterparty_id,
        counterparty_name=names.get(settlement.counterparty_id, ""),
        purchase_order_id=settlement.purchase_order_id,
        sales_order_id=settlement.sales_order_id,
        instrument_kind=cast(InstrumentKind, settlement.instrument_kind),
        instrument_id=settlement.instrument_id,
        instrument_name=names.get(settlement.instrument_id, ""),
        amount_irr=money(settlement.amount_irr),
        bank_fee_irr=(
            money(settlement.bank_fee_irr) if settlement.bank_fee_irr is not None else None
        ),
        currency_code=settlement.currency_code,
        original_amount=(
            money(settlement.original_amount) if settlement.original_amount is not None else None
        ),
        settlement_rate_effective_date=settlement.settlement_rate_effective_date,
        settlement_rate_version=settlement.settlement_rate_version,
        settlement_rate_irr=(
            money(settlement.settlement_rate_irr)
            if settlement.settlement_rate_irr is not None
            else None
        ),
        settlement_rate_source=settlement.settlement_rate_source,
        rate_confirmed_by=uuid.UUID(confirmed_by) if confirmed_by is not None else None,
        rate_confirmed_at=datetime.fromisoformat(confirmed_at)
        if confirmed_at is not None
        else None,
        reference=settlement.reference,
        status=status,
        journal_id=journal.id if journal is not None else None,
        journal_number=journal.journal.number if journal is not None else None,
        reversal_id=reversal_id if journal is not None else None,
        version=journal.version if journal is not None else None,
        digest=journal.digest if journal is not None else None,
        evidence=operation["evidence"] if operation is not None else None,
        allocated_irr=operation["allocated_irr"] if operation is not None else None,
        advance_irr=operation["advance_irr"] if operation is not None else None,
        remaining_advance_irr=remaining_advance,
        advance_original_amount=original_advance,
        remaining_advance_original_amount=remaining_original,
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
    return _record(session, access, scoped_settlement(session, access, settlement_id))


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


def _remaining_irr(amount: Decimal, settled: Decimal, credited: Decimal) -> Decimal:
    with localcontext(prec=65):
        return amount - settled - credited


def invoice_balance(
    session: Session,
    access: CompanyAccess,
    direction: Direction,
    invoice_id: uuid.UUID,
    *,
    as_of: date,
    lock: bool = False,
) -> InvoiceBalance:
    _require_view(access)
    _require_counterparty_access(access, direction)
    if lock:
        lock_invoice(session, access.company_id, invoice_id)
    ids = [invoice_id]
    invoices = _invoices(session, access, direction, invoice_ids=ids, as_of=as_of)
    if not invoices or (invoices[0].opening_on or invoices[0].invoice_date) > as_of:
        raise NotFoundError("posted invoice not found at the selected cutoff")
    invoice = invoices[0]
    paid = settled_amounts(session, access.company_id, ids, direction=direction, as_of=as_of)
    credit = credited_amounts(session, access.company_id, ids, direction=direction, as_of=as_of)
    settled, credited = paid.get(invoice_id, Decimal(0)), credit.get(invoice_id, Decimal(0))
    original_amount = None
    if invoice.original_amount is not None:
        original_settled = settled_amounts(
            session, access.company_id, ids,
            direction=direction, as_of=as_of, original_currency=True,
        )
        original_amount = _open_original_amount(
            invoice, settled, original_settled.get(invoice_id, Decimal(0)), credited,
            credited_amounts(
                session, access.company_id, ids, direction=direction, as_of=as_of,
                original_currency=True,
            ).get(invoice_id, Decimal(0)),
        )
    return InvoiceBalance(
        invoice.branch_id,
        invoice.order_id,
        invoice.counterparty_id,
        invoice.due_date,
        money(invoice.amount),
        money(settled),
        money(credited),
        money(max(_remaining_irr(invoice.amount, settled, credited), Decimal(0))),
        invoice.currency_code,
        money(max(original_amount, Decimal(0))) if original_amount is not None else None,
    )


def open_items(
    session: Session,
    access: CompanyAccess,
    *,
    direction: Direction,
    as_of: date,
    counterparty_id: uuid.UUID | None = None,
    branch_id: uuid.UUID | None = None,
) -> list[OpenItem]:
    """Invoice balances still open at ``as_of``, aged by days past their due date.

    Missing due dates stay unknown and are reported in their own bucket.
    """
    _require_view(access)
    _require_counterparty_access(access, direction)
    invoices = [
        invoice
        for invoice in _invoices(
            session, access, direction, counterparty_id=counterparty_id, branch_id=branch_id,
            as_of=as_of,
        )
        if (invoice.opening_on or invoice.invoice_date) <= as_of
    ]
    ids = [invoice.invoice_id for invoice in invoices]
    foreign_ids = [item.invoice_id for item in invoices if item.currency_code]
    settled = settled_amounts(session, access.company_id, ids, direction=direction, as_of=as_of)
    settled_original = settled_amounts(
        session,
        access.company_id,
        foreign_ids,
        direction=direction,
        as_of=as_of,
        original_currency=True,
    )
    credited = credited_amounts(session, access.company_id, ids, direction=direction, as_of=as_of)
    credited_original = credited_amounts(
        session, access.company_id, foreign_ids, direction=direction, as_of=as_of,
        original_currency=True,
    )
    names = _names(session, access, {invoice.counterparty_id for invoice in invoices})
    items: list[OpenItem] = []
    for invoice in invoices:
        paid = settled.get(invoice.invoice_id, Decimal(0))
        credit = credited.get(invoice.invoice_id, Decimal(0))
        remaining = _remaining_irr(invoice.amount, paid, credit)
        if remaining <= 0:
            continue
        open_original = _open_original_amount(
            invoice, paid, settled_original.get(invoice.invoice_id, Decimal(0)), credit,
            credited_original.get(invoice.invoice_id, Decimal(0)),
        )
        overdue = (as_of - invoice.due_date).days if invoice.due_date else None
        items.append(
            OpenItem(
                invoice_id=invoice.invoice_id,
                order_id=invoice.order_id,
                branch_id=invoice.branch_id,
                counterparty_id=invoice.counterparty_id,
                counterparty_name=names.get(invoice.counterparty_id, ""),
                invoice_reference=invoice.reference,
                invoice_date=invoice.invoice_date,
                due_date=invoice.due_date,
                amount_irr=money(invoice.amount),
                settled_irr=money(paid),
                credited_irr=money(credit),
                open_irr=money(remaining),
                currency_code=invoice.currency_code,
                original_amount=(
                    money(invoice.original_amount) if invoice.original_amount is not None else None
                ),
                open_original_amount=money(open_original) if open_original is not None else None,
                carrying_rate_irr=(
                    money(invoice.carrying_rate_irr)
                    if invoice.carrying_rate_irr is not None
                    else None
                ),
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
