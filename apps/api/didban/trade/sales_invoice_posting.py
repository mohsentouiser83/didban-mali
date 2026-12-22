"""Post a customer receivable with its matching sales effect after approval."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Final, Literal, NotRequired, TypedDict, cast

from sqlalchemy import and_, func, select, tuple_
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fx_rates.carrying import lock_invoices_book
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import MAX_LINES, DraftInput, LineInput, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import get_accounts, require_branch
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole, Company
from didban.persistence.sales_dispatch_models import SalesDispatchLine, SalesDispatchPosted
from didban.persistence.sales_invoice_models import (
    SalesInvoiceAllocation,
    SalesInvoiceDeliveryObligation,
    SalesInvoiceReceivable,
)
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentMatch
from didban.persistence.trade_models import TradeOrder
from didban.settlement.invoice_balances import outstanding
from didban.tax import invoice_vat
from didban.trade import delivery_obligations, documents, orders, sales_credit, sales_discounts
from didban.trade.invoice_matching import (
    InvoiceLineInput,
    InvoiceMovementMatch,
    calculate_invoice_allocations,
    invoice_reference_key,
)

MAX_REFERENCE: Final = 120
MAX_EVIDENCE: Final = 240
BillingTiming = Literal["after_delivery", "before_delivery"]
_DELIVERY_OBLIGATION_ROLE: Final = "billed_delivery_obligation"
_MAX_RECEIVABLE_RIAL: Final = 10**26 - 1
_STANDARD: Final = {
    "issuer": "Iranian Audit Organization",
    "standard": "43",
    "applicable_fiscal_years_from_jalali": "1404-01-01",
    "source": "https://github.com/seiahposh/accounting-iran-standards/blob/master/"
    "standards/43-revenue-from-contracts/source/standard.md",
}
_POLICY: Final = {
    "decisions": ["D04", "D19", "D29"],
    "scope": "domestic_irr_fixed_consideration_no_vat",
    "standard": {**_STANDARD, "sections": [105, 107, 108]},
}
_BEFORE_DELIVERY_POLICY: Final = {
    **_POLICY,
    "billing_basis": "D04_documented_billed_delivery_obligation",
    "standard": {**_STANDARD, "sections": [105, 106, 108, 133]},
}


@dataclass(frozen=True)
class PreparationInput:
    version: int | None
    invoice_reference: str
    entitlement_confirmed: bool
    entitlement_evidence: str
    no_vat_confirmed: bool
    vat_basis: str
    due_date: date | None
    billing_timing: BillingTiming = "after_delivery"
    delivery_obligation_evidence: str | None = None
    discount: sales_discounts.DiscountInput | None = None
    expected_vat_irr: Decimal | None = None


class _MatchEvidence(TypedDict):
    dispatch_id: str
    dispatch_line_id: str
    dispatch_journal_id: str
    dispatch_journal_version: int
    dispatch_journal_digest: str
    contract_asset_account_id: str
    contract_asset_debit_positions: list[int]
    quantity: str
    cleared_irr: str
    discount_irr: NotRequired[str]


class _LineEvidence(TypedDict):
    invoice_line_id: str
    item_name: str
    unit: str
    quantity: str
    net_irr: str
    matches: list[_MatchEvidence]
    gross_irr: NotRequired[str]
    line_discount_irr: NotRequired[str]
    invoice_discount_irr: NotRequired[str]
    net_original_amount: NotRequired[str]
    line_discount_original_amount: NotRequired[str]
    invoice_discount_original_amount: NotRequired[str]


class _Operation(TypedDict):
    source: dict[str, str | None]
    account_mappings: dict[str, object]
    invoice_reference: str
    reference_key: str
    entitlement_evidence: str
    vat_basis: str
    due_date: str | None
    receivable_irr: str
    lines: list[_LineEvidence]
    billing_timing: NotRequired[BillingTiming]
    delivery_obligation_evidence: NotRequired[str]
    discount_evidence: NotRequired[str]
    receivable_original_amount: NotRequired[str]
    vat: NotRequired[dict]


@dataclass(frozen=True)
class EntryRecord:
    account_code: str
    account_title: str
    side: str
    amount_irr: str


@dataclass(frozen=True)
class PostingRecord:
    invoice_id: uuid.UUID
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    status: documents.DocumentStatus
    customer_name: str
    invoice_reference: str
    entitlement_evidence: str
    vat_basis: str
    due_date: date | None
    billing_timing: BillingTiming
    delivery_obligation_evidence: str | None
    undelivered_irr: str | None
    receivable_irr: str
    outstanding_irr: str | None
    posted_at: datetime | None
    lines: list[_LineEvidence]
    entries: tuple[EntryRecord, ...]
    discount_evidence: str | None = None
    receivable_original_amount: str | None = None
    vat_irr: str | None = None
    number: str | None = None


@dataclass(frozen=True)
class _DispatchAsset:
    leg: LedgerLeg
    positions: list[int]


@dataclass(frozen=True)
class _MatchedDispatch:
    match: TradeDocumentMatch
    line: SalesDispatchLine
    version: JournalVersion
    asset: _DispatchAsset

    def evidence(self, value: Decimal) -> _MatchEvidence:
        return {
            "dispatch_id": str(self.line.dispatch_id),
            "dispatch_line_id": str(self.line.dispatch_line_id),
            "dispatch_journal_id": str(self.version.journal_id),
            "dispatch_journal_version": self.version.version,
            "dispatch_journal_digest": self.version.digest,
            "contract_asset_account_id": str(self.asset.leg.account_id),
            "contract_asset_debit_positions": self.asset.positions,
            "quantity": money(self.match.quantity),
            "cleared_irr": money(value),
        }


@dataclass(frozen=True)
class _InvoicePlan:
    lines: list[_LineEvidence]
    credits: dict[LedgerLeg, int]
    receivable_irr: int
    discount_irr: int = 0
    discount_evidence: str | None = None
    receivable_original_amount: str | None = None


@dataclass(frozen=True)
class _Accounts:
    receivable: ChartAccount
    role_version: int
    historical: dict[uuid.UUID, ChartAccount]
    obligation: tuple[ChartAccount, int] | None = None
    discount: tuple[ChartAccount, int] | None = None

    def evidence(self) -> dict[str, object]:
        evidence: dict[str, object] = {
            "receivable": {
                "account_id": str(self.receivable.id),
                "account_version": self.receivable.version,
                "role_version": self.role_version,
            },
            "historical_contract_assets": {
                str(identity): account.version for identity, account in self.historical.items()
            },
        }
        if self.obligation is not None:
            account, version = self.obligation
            evidence["delivery_obligation"] = {
                "account_id": str(account.id),
                "account_version": account.version,
                "role_version": version,
            }
        if self.discount is not None:
            account, version = self.discount
            evidence["discount"] = {
                "account_id": str(account.id),
                "account_version": account.version,
                "role_version": version,
            }
        return evidence


def _invoice_source(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    *,
    write: bool = False,
) -> tuple[TradeOrder, TradeDocument]:
    access.require("inventory", "view")
    access.require("journals", "view")
    query = select(Company.profile).where(
        Company.id == access.company_id, Company.status == "active"
    )
    if session.scalar(query.with_for_update(read=True) if write else query) != "commercial":
        raise NotFoundError("commercial sales invoice not found")
    return documents.get_document(
        session,
        access,
        kind="sale",
        order_id=order_id,
        document_type="invoice",
        document_id=invoice_id,
    )


def _validated_source(
    session: Session, access: CompanyAccess, order: TradeOrder, invoice: TradeDocument
) -> dict[str, str | None]:
    warehouse = documents.get_active_warehouse(session, access, invoice.warehouse_id)
    effective_branch = warehouse.branch_id if warehouse.branch_id is not None else order.branch_id
    if effective_branch != invoice.branch_id:
        raise ConflictError("invoice warehouse branch changed", field_name="version")
    require_branch(session, access, order.branch_id, lock=True)
    if invoice.branch_id != order.branch_id:
        require_branch(session, access, invoice.branch_id, lock=True)
    master_data.require_reference(
        session,
        access,
        record_id=order.counterparty_id,
        kind="counterparty",
        field_name="customer_id",
        branch_id=invoice.branch_id,
    )
    return {
        "invoice_id": str(invoice.id),
        "order_id": str(order.id),
        **orders.contract_evidence(order),
        **documents.invoice_rate_evidence(session, invoice),
        "customer_id": str(order.counterparty_id),
        "customer_name": order.counterparty_name,
        "document_date": invoice.document_date.isoformat(),
        "warehouse_id": str(warehouse.id),
        "warehouse_branch_id": str(warehouse.branch_id)
        if warehouse.branch_id is not None
        else None,
        "branch_id": str(invoice.branch_id) if invoice.branch_id is not None else None,
    }


def _require_unique_reference(session: Session, invoice: TradeDocument, reference_key: str) -> None:
    lock_key = f"didban.trade.sales-invoice:{invoice.company_id}:{reference_key}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0))))
    existing = session.scalar(
        select(SalesInvoiceReceivable.invoice_id).where(
            SalesInvoiceReceivable.company_id == invoice.company_id,
            SalesInvoiceReceivable.reference_key == reference_key,
            SalesInvoiceReceivable.invoice_id != invoice.id,
        )
    )
    if existing is not None:
        raise ConflictError("sales invoice reference already used", field_name="invoice_reference")


_MatchRow = tuple[
    TradeDocumentMatch, SalesDispatchLine | None, SalesDispatchPosted | None, JournalVersion | None
]


def _match_rows(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    invoice: TradeDocument,
    line_ids: set[uuid.UUID],
) -> list[_MatchRow]:
    query = (
        select(TradeDocumentMatch, SalesDispatchLine, SalesDispatchPosted, JournalVersion)
        .join(
            SalesDispatchLine,
            and_(
                SalesDispatchLine.company_id == TradeDocumentMatch.company_id,
                SalesDispatchLine.dispatch_line_id == TradeDocumentMatch.movement_line_id,
                SalesDispatchLine.order_id == invoice.order_id,
                SalesDispatchLine.order_line_id == TradeDocumentMatch.order_line_id,
            ),
            isouter=True,
        )
        .join(
            SalesDispatchPosted,
            and_(
                SalesDispatchPosted.company_id == SalesDispatchLine.company_id,
                SalesDispatchPosted.dispatch_id == SalesDispatchLine.dispatch_id,
                SalesDispatchPosted.order_id == invoice.order_id,
                SalesDispatchPosted.customer_id == order.counterparty_id,
                SalesDispatchPosted.warehouse_id == invoice.warehouse_id,
                SalesDispatchPosted.branch_id == invoice.branch_id,
            ),
            isouter=True,
        )
        .join(
            Journal,
            and_(
                Journal.company_id == SalesDispatchPosted.company_id,
                Journal.id == SalesDispatchPosted.journal_id,
                Journal.sales_dispatch_id == SalesDispatchPosted.dispatch_id,
                Journal.posted_at.is_not(None),
            ),
            isouter=True,
        )
        .join(
            JournalVersion,
            and_(
                journals.current_revision_join(),
                *journals.allowed_revisions(access),
            ),
            isouter=True,
        )
        .where(
            TradeDocumentMatch.company_id == invoice.company_id,
            TradeDocumentMatch.invoice_line_id.in_(line_ids),
        )
        .order_by(TradeDocumentMatch.invoice_line_id, TradeDocumentMatch.movement_line_id)
    )
    return list(session.execute(query).tuples())


def _dispatch_assets(
    session: Session,
    order: TradeOrder,
    rows: Sequence[_MatchRow],
    relieved: dict[uuid.UUID, int],
) -> dict[uuid.UUID, _DispatchAsset]:
    sources = {
        revision.journal_id: (dispatch, revision)
        for _, _, dispatch, revision in rows
        if dispatch is not None and revision is not None
    }
    asset_slots: dict[tuple[uuid.UUID, int, uuid.UUID], SalesDispatchPosted] = {}
    for dispatch, revision in sources.values():
        review = revision.operation or {}
        mapping = review.get("account_mappings", {}).get("sales", {}).get("unbilled_sales")
        if mapping is not None and review.get("no_vat_confirmed") is True:
            asset_slots[
                (revision.journal_id, revision.version, uuid.UUID(mapping["account_id"]))
            ] = dispatch
    query = (
        select(JournalLine)
        .where(
            JournalLine.company_id == order.company_id,
            tuple_(JournalLine.journal_id, JournalLine.version, JournalLine.account_id).in_(
                list(asset_slots)
            ),
            JournalLine.side == "debit",
            JournalLine.is_replacement.is_(False),
        )
        .order_by(JournalLine.position)
    )
    debits: dict[uuid.UUID, list[JournalLine]] = defaultdict(list)
    for debit in session.scalars(query):
        debits[debit.journal_id].append(debit)
    assets = {}
    for (journal_id, _, _), dispatch in asset_slots.items():
        lines = debits[journal_id]
        legs = {LedgerLeg.from_line(line) for line in lines}
        unbilled = int(dispatch.revenue_irr) - relieved.get(dispatch.dispatch_id, 0)
        if len(legs) != 1 or sum(int(line.amount_irr) for line in lines) != unbilled:
            continue
        leg = legs.pop()
        details = (leg.detail1_id, leg.detail2_id)
        if order.counterparty_id not in details or any(
            detail not in (None, order.counterparty_id) for detail in details
        ):
            continue
        assets[journal_id] = _DispatchAsset(leg, [line.position for line in lines])
    return assets


def _allocated_prior(
    session: Session, company_id: uuid.UUID, dispatch_line_ids: set[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    query = (
        select(SalesInvoiceAllocation.dispatch_line_id, func.sum(SalesInvoiceAllocation.quantity))
        .where(
            SalesInvoiceAllocation.company_id == company_id,
            SalesInvoiceAllocation.dispatch_line_id.in_(dispatch_line_ids),
        )
        .group_by(SalesInvoiceAllocation.dispatch_line_id)
    )
    return dict(session.execute(query).tuples().all())


def _resolve_matches(
    rows: Sequence[_MatchRow],
    invoice: TradeDocument,
    assets: dict[uuid.UUID, _DispatchAsset],
    fulfilled: dict[uuid.UUID, tuple[Decimal, Decimal]],
    index: int,
) -> tuple[_MatchedDispatch, ...]:
    matches = []
    for match_index, (match, line, dispatch, version) in enumerate(rows):
        field = f"lines.{index}.matches.{match_index}.document_line_id"
        if line is None or dispatch is None or version is None:
            raise InvalidInputError(
                "match a posted dispatch in the same warehouse and branch", field_name=field
            )
        if dispatch.document_date > invoice.document_date:
            raise InvalidInputError(
                "invoice date precedes a matched dispatch", field_name="document_date"
            )
        if fulfilled.get(line.dispatch_line_id, (Decimal(0), Decimal(0)))[0] == line.quantity:
            raise InvalidInputError(
                "dispatch has no unbilled quantity on the matched line", field_name=field
            )
        asset = assets.get(version.journal_id)
        if asset is None:
            raise InvalidInputError(
                "posted dispatch contract asset evidence is unavailable", field_name=field
            )
        matches.append(_MatchedDispatch(match, line, version, asset))
    return tuple(matches)


def _plan_after_delivery(
    session: Session, access: CompanyAccess, order: TradeOrder, invoice: TradeDocument
) -> _InvoicePlan:
    source_lines = documents.document_lines(session, invoice)
    rows = _match_rows(session, access, order, invoice, {line.id for line, _ in source_lines})
    totals = delivery_obligations.dispatch_fulfillment_totals(
        session,
        invoice.company_id,
        {dispatch.dispatch_id for _, _, dispatch, _ in rows if dispatch},
    )
    fulfilled: dict[uuid.UUID, tuple[Decimal, Decimal]] = {
        line_id: (quantity, amount) for _, line_id, quantity, amount in totals
    }
    relieved: dict[uuid.UUID, int] = defaultdict(int)
    for dispatch_id, _, _, amount in totals:
        relieved[dispatch_id] += int(amount)
    assets = _dispatch_assets(session, order, rows, relieved)
    prior = _allocated_prior(
        session, invoice.company_id, {match.movement_line_id for match, _, _, _ in rows}
    )
    by_line: dict[uuid.UUID, list[_MatchRow]] = defaultdict(list)
    for row in rows:
        by_line[row[0].invoice_line_id].append(row)
    inputs, matched = [], []
    for index, (line, order_line) in enumerate(source_lines):
        line_matches = _resolve_matches(by_line[line.id], invoice, assets, fulfilled, index)
        if line.unit_price_irr is None:
            raise InvalidInputError(
                "invoice line price required", field_name=f"lines.{index}.unit_price_irr"
            )
        inputs.append(
            InvoiceLineInput(
                line.quantity,
                line.unit_price_irr,
                order_line.unit_price_irr,
                tuple(
                    InvoiceMovementMatch(
                        match.line.dispatch_line_id,
                        match.match.quantity,
                        match.line.quantity
                        - fulfilled.get(match.line.dispatch_line_id, (Decimal(0), Decimal(0)))[0],
                        match.line.revenue_irr
                        - fulfilled.get(match.line.dispatch_line_id, (Decimal(0), Decimal(0)))[1],
                        prior.get(match.line.dispatch_line_id, Decimal(0)),
                    )
                    for match in line_matches
                ),
            )
        )
        matched.append(line_matches)
    values = calculate_invoice_allocations(inputs, movement="dispatch")
    evidence: list[_LineEvidence] = []
    credits: dict[LedgerLeg, int] = defaultdict(int)
    for (line, order_line), matches, amounts in zip(source_lines, matched, values, strict=True):
        evidence.append(
            {
                "invoice_line_id": str(line.id),
                "item_name": order_line.item_name,
                "unit": order_line.unit,
                "quantity": money(line.quantity),
                "net_irr": str(sum(int(amount) for amount in amounts)),
                "matches": [
                    match.evidence(amount) for match, amount in zip(matches, amounts, strict=True)
                ],
            }
        )
        for match, amount in zip(matches, amounts, strict=True):
            credits[match.asset.leg] += int(amount)
    return _InvoicePlan(evidence, credits, sum(credits.values()))


def _plan_before_delivery(
    session: Session, order: TradeOrder, invoice: TradeDocument
) -> _InvoicePlan:
    delivery_obligations.require_supported_fiscal_start(
        session, invoice.company_id, invoice.document_date
    )
    source_lines = documents.document_lines(session, invoice)
    posted_match = session.scalar(
        select(TradeDocumentMatch.invoice_line_id)
        .join(
            SalesDispatchLine,
            and_(
                SalesDispatchLine.company_id == TradeDocumentMatch.company_id,
                SalesDispatchLine.dispatch_line_id == TradeDocumentMatch.movement_line_id,
            ),
        )
        .where(
            TradeDocumentMatch.company_id == invoice.company_id,
            TradeDocumentMatch.invoice_line_id.in_({line.id for line, _ in source_lines}),
        )
        .limit(1)
    )
    if posted_match is not None:
        raise InvalidInputError(
            "a before-delivery invoice cannot match a posted dispatch", field_name="lines"
        )
    delivered = dict(
        session.execute(
            select(SalesDispatchLine.order_line_id, func.sum(SalesDispatchLine.quantity))
            .where(
                SalesDispatchLine.company_id == order.company_id,
                SalesDispatchLine.order_id == order.id,
            )
            .group_by(SalesDispatchLine.order_line_id)
        ).tuples().all()
    )
    committed = delivery_obligations.open_quantities(session, order.company_id, order.id)
    evidence: list[_LineEvidence] = []
    for index, (line, order_line) in enumerate(source_lines):
        used = delivered.get(order_line.id, Decimal(0)) + committed.get(order_line.id, Decimal(0))
        if used + line.quantity > order_line.quantity:
            raise InvalidInputError(
                "invoice exceeds the remaining order quantity available for billing"
                " before delivery",
                field_name=f"lines.{index}.quantity",
            )
        committed[order_line.id] = committed.get(order_line.id, Decimal(0)) + line.quantity
        if line.unit_price_irr is None or line.unit_price_irr != order_line.unit_price_irr:
            raise InvalidInputError(
                "invoice price differs from the order price",
                field_name=f"lines.{index}.unit_price_irr",
            )
        amount = Fraction(line.unit_price_irr) * Fraction(line.quantity)
        if amount.denominator != 1 or amount <= 0:
            raise InvalidInputError(
                "billed delivery obligation requires a positive whole-rial amount",
                field_name=f"lines.{index}.quantity",
            )
        evidence.append(
            {
                "invoice_line_id": str(line.id),
                "item_name": order_line.item_name,
                "unit": order_line.unit,
                "quantity": money(line.quantity),
                "net_irr": str(amount.numerator),
                "matches": [],
            }
        )
    return _InvoicePlan(evidence, {}, sum(int(line["net_irr"]) for line in evidence))


def _plan_invoice(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    invoice: TradeDocument,
    timing: BillingTiming,
    discount: sales_discounts.DiscountInput | None = None,
) -> _InvoicePlan:
    plan = (
        _plan_before_delivery(session, order, invoice)
        if timing == "before_delivery"
        else _plan_after_delivery(session, access, order, invoice)
    )
    if discount is not None:
        plan = _discounted(plan, discount, invoice.rate_irr if invoice.currency_code else None)
    if not 0 < plan.receivable_irr <= _MAX_RECEIVABLE_RIAL:
        raise InvalidInputError("invoice exceeds the receivable amount limit", field_name="lines")
    return plan


def _original_discount_amount(irr: int, rate: Decimal, field: str) -> str:
    scaled = Fraction(irr * 10**10) / Fraction(rate)
    if scaled.denominator != 1 or scaled.numerator >= 10**30:
        raise InvalidInputError(
            "discount allocation does not convert exactly to the invoice currency",
            field_name=field,
        )
    with localcontext(prec=65):
        return money(Decimal(scaled.numerator).scaleb(-10))


def _discounted(
    plan: _InvoicePlan, discount: sales_discounts.DiscountInput, rate: Decimal | None,
) -> _InvoicePlan:
    gross = {uuid.UUID(line["invoice_line_id"]): int(line["net_irr"]) for line in plan.lines}
    line_amounts, invoice_amounts, evidence = sales_discounts.amounts(discount, gross)
    total = sum(line_amounts) + sum(invoice_amounts)
    if not total:
        return plan
    for line, line_discount, invoice_discount in zip(
        plan.lines, line_amounts, invoice_amounts, strict=True,
    ):
        base = int(line["net_irr"])
        net = base - line_discount - invoice_discount
        line.update(
            gross_irr=str(base), net_irr=str(net), line_discount_irr=str(line_discount),
            invoice_discount_irr=str(invoice_discount),
        )
        if rate is not None:
            line.update(
                net_original_amount=_original_discount_amount(net, rate, "discount"),
                line_discount_original_amount=_original_discount_amount(
                    line_discount, rate, "discount.lines",
                ),
                invoice_discount_original_amount=_original_discount_amount(
                    invoice_discount, rate, "discount.invoice_irr",
                ),
            )
        if line["matches"]:
            values = [int(match["cleared_irr"]) for match in line["matches"]]
            for match, share in zip(
                line["matches"], sales_discounts.allocate(base - net, values), strict=True,
            ):
                match["discount_irr"] = str(share)
    net_receivable = plan.receivable_irr - total
    original = _original_discount_amount(net_receivable, rate, "discount") if rate else None
    return _InvoicePlan(plan.lines, plan.credits, net_receivable, total, evidence, original)


def _discount_review(evidence: _Operation) -> sales_discounts.DiscountInput | None:
    if "discount_evidence" not in evidence:
        return None
    invoice = sum(int(line.get("invoice_discount_irr", "0")) for line in evidence["lines"])
    return sales_discounts.DiscountInput(
        invoice_irr=str(invoice), evidence=evidence["discount_evidence"],
        lines=tuple(
            sales_discounts.LineDiscount(
                uuid.UUID(line["invoice_line_id"]), line["line_discount_irr"],
            )
            for line in evidence["lines"] if int(line.get("line_discount_irr", "0"))
        ),
    )


def _customer_account(account: ChartAccount | None, side: Literal["credit", "debit"]) -> bool:
    return (
        account is not None
        and account.is_active
        and account.level == "subsidiary"
        and account.normal_balance == side
        and not account.code.startswith("9")
        and "counterparty" in (account.detail1_type, account.detail2_type)
        and (not account.detail1_required or account.detail1_type == "counterparty")
        and (not account.detail2_required or account.detail2_type == "counterparty")
    )


def _billed_obligation_mapping(session: Session, access: CompanyAccess) -> tuple[ChartAccount, int]:
    roles = {
        role.role: role
        for role in session.scalars(
            select(ChartAccountRole)
            .where(
                ChartAccountRole.company_id == access.company_id,
                ChartAccountRole.role.in_(
                    (_DELIVERY_OBLIGATION_ROLE, "customer_advance", "sales_revenue")
                ),
            )
            .execution_options(populate_existing=True)
        )
    }
    mapping = roles.pop(_DELIVERY_OBLIGATION_ROLE, None)
    if mapping is not None and all(
        role.account_id != mapping.account_id for role in roles.values()
    ):
        account = get_accounts(session, access, {mapping.account_id}).get(mapping.account_id)
        if account is not None and _customer_account(account, "credit"):
            return account, mapping.version
    raise InvalidInputError(
        "configure a separate billed delivery obligation account with a customer detail",
        field_name="account_mapping",
    )


def _account_mappings(
    session: Session, access: CompanyAccess, plan: _InvoicePlan, timing: BillingTiming
) -> _Accounts:
    chart.lock_chart(session, access.company_id, for_posting=True)
    mapping = session.get(
        ChartAccountRole,
        (access.company_id, "receivable_trade"),
        with_for_update={"read": True},
        populate_existing=True,
    )
    if mapping is None:
        raise InvalidInputError(
            "configure an active trade receivable account with a customer detail",
            field_name="account_mapping",
        )
    historical_ids = {leg.account_id for leg in plan.credits}
    accounts = get_accounts(session, access, historical_ids | {mapping.account_id})
    receivable = accounts.get(mapping.account_id)
    if (
        receivable is None
        or receivable.id in historical_ids
        or not _customer_account(receivable, "debit")
    ):
        raise InvalidInputError(
            "configure an active trade receivable account with a customer detail",
            field_name="account_mapping",
        )
    historical = {
        identity: accounts[identity] for identity in historical_ids if identity in accounts
    }
    if historical.keys() != historical_ids or any(
        not item.is_active for item in historical.values()
    ):
        raise InvalidInputError(
            "a dispatch contract asset account is unavailable", field_name="account_mapping"
        )
    obligation = (
        _billed_obligation_mapping(session, access) if timing == "before_delivery" else None
    )
    discount = None
    if plan.discount_irr and timing == "after_delivery":
        discount = sales_discounts.account(session, access)
        if discount[0].id in {*historical_ids, receivable.id}:
            raise InvalidInputError(
                "configure a distinct discount account", field_name="account_mapping",
            )
    return _Accounts(receivable, mapping.version, historical, obligation, discount)


def _customer_leg(account: ChartAccount, customer_id: uuid.UUID) -> LedgerLeg:
    return LedgerLeg(
        account.id,
        customer_id if account.detail1_type == "counterparty" else None,
        customer_id if account.detail2_type == "counterparty" else None,
    )


def _journal_lines(
    order: TradeOrder, plan: _InvoicePlan, accounts: _Accounts, vat: invoice_vat.Vat,
) -> tuple[LineInput, ...]:
    customer = _customer_leg(accounts.receivable, order.counterparty_id)
    result = customer.whole_rial_lines(plan.receivable_irr + vat.total, "debit")
    if accounts.discount is not None:
        discount = _customer_leg(accounts.discount[0], order.counterparty_id)
        result.extend(discount.whole_rial_lines(plan.discount_irr, "debit"))
    if accounts.obligation is not None:
        obligation = _customer_leg(accounts.obligation[0], order.counterparty_id)
        result.extend(obligation.whole_rial_lines(plan.receivable_irr, "credit"))
    else:
        for leg, amount in plan.credits.items():
            result.extend(leg.whole_rial_lines(amount, "credit"))
    if {line.account_id for line in vat.lines}.intersection(line.account_id for line in result):
        raise InvalidInputError("use a separate output VAT account", field_name="account_mapping")
    result.extend(vat.lines)
    if len(result) > MAX_LINES:
        raise InvalidInputError("invoice requires too many journal lines", field_name="lines")
    return tuple(result)


def _evidence(record: journals.JournalRecord) -> _Operation:
    if not record.revision.operation:
        raise ConflictError("invoice journal is missing its review evidence", field_name="version")
    return cast(_Operation, record.revision.operation)


def _posting_record(
    session: Session, invoice_id: uuid.UUID, record: journals.JournalRecord
) -> PostingRecord:
    evidence = _evidence(record)
    posted = record.journal.posted_at is not None
    receivable = (
        session.get(SalesInvoiceReceivable, (record.journal.company_id, invoice_id))
        if posted
        else None
    )
    if posted and receivable is None:
        raise RuntimeError("posted sales invoice is missing its receivable")
    due_date = evidence["due_date"]
    timing = evidence.get("billing_timing", "after_delivery")
    vat = evidence.get("vat", {}).get("total_irr")
    undelivered_irr = None
    if receivable is not None and timing == "before_delivery":
        obligation = receivable.amount_irr - Decimal(vat or "0")
        undelivered_irr = money(
            delivery_obligations.remaining_amount(
                session, record.journal.company_id, invoice_id, obligation,
            )
        )
    return PostingRecord(
        invoice_id=invoice_id,
        journal_id=record.id,
        journal_number=record.journal.number,
        number=(record.journal.approval or {}).get("source_number"),
        version=record.version,
        digest=record.digest,
        status="posted" if posted else "draft",
        customer_name=evidence["source"]["customer_name"] or "",
        invoice_reference=evidence["invoice_reference"],
        entitlement_evidence=evidence["entitlement_evidence"],
        vat_basis=evidence["vat_basis"],
        vat_irr=vat,
        due_date=date.fromisoformat(due_date) if due_date is not None else None,
        billing_timing=timing,
        delivery_obligation_evidence=evidence.get("delivery_obligation_evidence"),
        undelivered_irr=undelivered_irr,
        receivable_irr=evidence["receivable_irr"],
        outstanding_irr=money(outstanding(session, receivable)) if receivable is not None else None,
        posted_at=record.journal.posted_at,
        discount_evidence=evidence.get("discount_evidence"),
        receivable_original_amount=(
            evidence.get("receivable_original_amount")
            or evidence["source"].get("original_currency_amount")
        ),
        lines=evidence["lines"],
        entries=tuple(
            EntryRecord(line.account_code, line.account_title, line.side, money(line.amount_irr))
            for line in record.lines
        ),
    )


def get_posting(
    session: Session, access: CompanyAccess, *, order_id: uuid.UUID, invoice_id: uuid.UUID
) -> PostingRecord | None:
    _invoice_source(session, access, order_id, invoice_id)
    record = journals.sales_invoice_detail(session, access, invoice_id)
    return _posting_record(session, invoice_id, record) if record is not None else None


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    review: PreparationInput,
) -> PostingRecord:
    access = orders.lock_current_membership(session, access)
    access.require("sales_invoices", "create")
    access.require("journals", "create")
    order, invoice = _invoice_source(session, access, order_id, invoice_id, write=True)
    documents.lock_order_documents(session, access.company_id, order.id)
    current = journals.sales_invoice_detail(session, access, invoice.id)
    if current is not None and current.journal.posted_at is not None:
        raise ConflictError("sales invoice is already posted", field_name="version")
    if review.entitlement_confirmed is not True:
        raise InvalidInputError(
            "confirm the unconditional right to payment", field_name="entitlement_confirmed"
        )
    reference = required_text(review.invoice_reference, "invoice_reference", maximum=MAX_REFERENCE)
    entitlement = required_text(
        review.entitlement_evidence, "entitlement_evidence", maximum=MAX_EVIDENCE
    )
    basis = required_text(review.vat_basis, "vat_basis", maximum=MAX_EVIDENCE)
    before_delivery = review.billing_timing == "before_delivery"
    billing_evidence: dict[str, object] = {}
    if before_delivery:
        if not review.delivery_obligation_evidence:
            raise InvalidInputError(
                "provide evidence of the billed delivery obligation",
                field_name="delivery_obligation_evidence",
            )
        billing_evidence = {
            "billing_timing": review.billing_timing,
            "delivery_obligation_evidence": required_text(
                review.delivery_obligation_evidence,
                "delivery_obligation_evidence",
                maximum=MAX_EVIDENCE,
            ),
        }
    elif review.delivery_obligation_evidence is not None:
        raise InvalidInputError(
            "delivery obligation evidence only applies to billing before delivery",
            field_name="delivery_obligation_evidence",
        )
    reference_key = invoice_reference_key(reference)
    _require_unique_reference(session, invoice, reference_key)
    source = _validated_source(session, access, order, invoice)
    plan = _plan_invoice(session, access, order, invoice, review.billing_timing, review.discount)
    vat = invoice_vat.plan(
        session, access, invoice, "sale",
        {line["invoice_line_id"]: int(line["net_irr"]) for line in plan.lines},
        expected=review.expected_vat_irr, no_vat_confirmed=review.no_vat_confirmed,
    )
    if plan.receivable_irr + vat.total > _MAX_RECEIVABLE_RIAL:
        raise InvalidInputError("invoice exceeds the receivable amount limit", field_name="lines")
    if plan.discount_evidence is not None:
        billing_evidence["discount_evidence"] = plan.discount_evidence
    if plan.receivable_original_amount is not None:
        billing_evidence["receivable_original_amount"] = plan.receivable_original_amount
    accounts = _account_mappings(session, access, plan, review.billing_timing)
    policy = _BEFORE_DELIVERY_POLICY if before_delivery else _POLICY
    if vat.evidence:
        policy = {**policy, "scope": "domestic_irr_reviewed_vat"}
    record = journals.prepare_sales_invoice(
        session,
        access,
        invoice_id=invoice.id,
        expected_version=review.version,
        draft=DraftInput(
            invoice.document_date,
            invoice.branch_id,
            f"فاکتور فروش {reference}",
            _journal_lines(order, plan, accounts, vat),
        ),
        operation={
            "policy": policy,
            **billing_evidence,
            "source": source,
            "invoice_reference": reference,
            "reference_key": reference_key,
            "entitlement_confirmed": True,
            "entitlement_evidence": entitlement,
            "no_vat_confirmed": review.no_vat_confirmed,
            **({"vat": vat.evidence} if vat.evidence else {}),
            "vat_basis": basis,
            "due_date": review.due_date.isoformat() if review.due_date is not None else None,
            "account_mappings": accounts.evidence(),
            "receivable_irr": str(plan.receivable_irr + vat.total),
            "lines": plan.lines,
        },
    )
    return _posting_record(session, invoice.id, record)


def _record_receivable(
    session: Session,
    order: TradeOrder,
    invoice: TradeDocument,
    journal_id: uuid.UUID,
    evidence: _Operation,
    accounts: _Accounts,
) -> None:
    due_date = evidence["due_date"]
    session.add(
        SalesInvoiceReceivable(
            company_id=invoice.company_id,
            invoice_id=invoice.id,
            order_id=order.id,
            customer_id=order.counterparty_id,
            journal_id=journal_id,
            invoice_reference=evidence["invoice_reference"],
            reference_key=evidence["reference_key"],
            due_date=date.fromisoformat(due_date) if due_date is not None else None,
            amount_irr=Decimal(evidence["receivable_irr"]),
            currency_code=invoice.currency_code,
            original_amount=(
                Decimal(evidence["receivable_original_amount"])
                if "receivable_original_amount" in evidence else invoice.original_currency_amount
            ),
            carrying_rate_irr=invoice.rate_irr,
            rate_effective_date=invoice.rate_effective_date,
            rate_version=invoice.rate_version,
            rate_source=invoice.rate_source,
            billing_timing=evidence.get("billing_timing", "after_delivery"),
        )
    )
    session.flush()
    if accounts.obligation is not None:
        order_lines = {
            str(line.id): order_line.id
            for line, order_line in documents.document_lines(session, invoice)
        }
        account, _ = accounts.obligation
        session.add_all(
            SalesInvoiceDeliveryObligation(
                company_id=invoice.company_id,
                invoice_id=invoice.id,
                invoice_line_id=uuid.UUID(line["invoice_line_id"]),
                order_id=order.id,
                order_line_id=order_lines[line["invoice_line_id"]],
                account_id=account.id,
                quantity=Decimal(line["quantity"]),
                amount_irr=Decimal(line["net_irr"]),
                discount_irr=(
                    Decimal(line.get("line_discount_irr", "0"))
                    + Decimal(line.get("invoice_discount_irr", "0"))
                ),
            )
            for line in evidence["lines"]
        )
    else:
        session.add_all(
            SalesInvoiceAllocation(
                company_id=invoice.company_id,
                invoice_id=invoice.id,
                invoice_line_id=uuid.UUID(line["invoice_line_id"]),
                dispatch_line_id=uuid.UUID(match["dispatch_line_id"]),
                quantity=Decimal(match["quantity"]),
                cleared_irr=Decimal(match["cleared_irr"]),
                discount_irr=Decimal(match.get("discount_irr", "0")),
            )
            for line in evidence["lines"]
            for match in line["matches"]
        )
    session.flush()


def post(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> PostingRecord:
    access = orders.lock_current_membership(session, access)
    access.require("sales_invoices", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    order, invoice = _invoice_source(session, access, order_id, invoice_id, write=True)
    documents.lock_order_documents(session, access.company_id, order.id)
    record = journals.sales_invoice_detail(session, access, invoice.id)
    if record is None:
        raise NotFoundError("invoice journal draft not found")
    if record.version != version or record.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    evidence = _evidence(record)
    discount = _discount_review(evidence)
    if discount is not None:
        access.require("sales_invoices", "approve_discount")
    if record.journal.posted_at is not None:
        return _posting_record(session, invoice.id, record)
    if invoice.currency_code is not None and invoice.currency_code != "IRR":
        lock_invoices_book(session, access.company_id)
    credit = sales_credit.posting_basis(session, access, order, invoice.document_date)

    timing = evidence.get("billing_timing", "after_delivery")
    _require_unique_reference(session, invoice, evidence["reference_key"])
    source = _validated_source(session, access, order, invoice)
    plan = _plan_invoice(session, access, order, invoice, timing, discount)
    if (
        evidence["source"] != source or evidence["lines"] != plan.lines
        or evidence.get("receivable_original_amount") != plan.receivable_original_amount
    ):
        raise ConflictError("invoice review evidence changed", field_name="version")
    posted = journals.post(
        session,
        access,
        journal_id=record.id,
        version=version,
        approved_digest=approved_digest,
        sales_invoice_id=invoice.id,
    )
    # Recheck under the ledger's fiscal and chart locks before saving the receivable.
    try:
        accounts = _account_mappings(session, access, plan, timing)
    except InvalidInputError:
        raise ConflictError(
            "invoice posting account mapping changed", field_name="version"
        ) from None
    if evidence["account_mappings"] != accounts.evidence():
        raise ConflictError("invoice posting account mapping changed", field_name="version")
    invoice_vat.verify(
        session, access, invoice, "sale", evidence.get("vat"),
        {line["invoice_line_id"]: int(line["net_irr"]) for line in plan.lines},
    )
    _record_receivable(session, order, invoice, posted.id, evidence, accounts)
    sales_credit.verify_posted(session, access, order, invoice.document_date, credit)
    return _posting_record(session, invoice.id, posted)
