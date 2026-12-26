"""Post a supplier invoice matched to previously posted purchase receipts."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Final, Literal, NotRequired, TypedDict, cast

from sqlalchemy import and_, func, select, text, tuple_
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fixed_assets import purchases
from didban.fx_rates.carrying import lock_invoices_book
from didban.inventory import purchase_cost_reclassification, receipt_costs
from didban.inventory.costing import PURCHASE_VAT_SOURCE
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import (
    MAX_LINES,
    DraftInput,
    LineInput,
    digest,
    money,
    required_text,
)
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import get_accounts, require_branch
from didban.ledger.receipt_evidence import posted_receipt_entry
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole, Company
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoiceAllocation,
    PurchaseInvoicePayable,
)
from didban.persistence.trade_document_models import (
    PurchaseInvoiceWithdrawal,
    TradeDocument,
    TradeDocumentLine,
    TradeDocumentMatch,
)
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.settlement.invoice_balances import credited_amounts, outstanding, settled_amounts
from didban.tax import invoice_vat
from didban.trade import documents, orders
from didban.trade.invoice_matching import (
    InvoiceLineInput,
    InvoiceMovementMatch,
    calculate_invoice_allocations,
    invoice_reference_key,
)

MAX_REFERENCE: Final = 120
MAX_VAT_BASIS: Final = 240
_PAYABLE_ROLE: Final = "payable_trade"
_MAX_PAYABLE_RIAL: Final = 10**26 - 1
_POLICY: Final = {"decisions": ["D03", "D29"], "scope": "domestic_irr_no_vat"}


@dataclass(frozen=True)
class PreparationInput:
    version: int | None
    invoice_reference: str
    no_vat_confirmed: bool
    vat_basis: str
    due_date: date | None
    expected_vat_irr: Decimal | None = None
    recoverable_vat_confirmed: bool = False
    nonrecoverable_vat_confirmed: bool = False
    nonrecoverable_vat_line_ids: tuple[uuid.UUID, ...] = ()
    expected_vat_original: Decimal | None = field(default=None, repr=False)


class _MatchEvidence(TypedDict):
    receipt_id: str
    receipt_line_id: str
    receipt_journal_id: str
    receipt_journal_version: int
    credit_position: int
    quantity: str
    cleared_irr: str


class _LineEvidence(TypedDict):
    invoice_line_id: str
    item_name: str
    unit: str
    quantity: str
    net_irr: str
    matches: list[_MatchEvidence]
    asset_category_id: NotRequired[str]


class _Operation(TypedDict):
    source: dict[str, str | None]
    account_mappings: dict[str, object]
    invoice_reference: str
    reference_key: str
    vat_basis: str
    due_date: str | None
    payable_irr: str
    lines: list[_LineEvidence]
    vat: NotRequired[dict]
    payable_original_amount: NotRequired[str]
    purchase_costs: NotRequired[list[dict]]
    linked_cost_journals: NotRequired[list[dict]]
    assets: NotRequired[dict[str, purchases.AssetDebit]]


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
    supplier_name: str
    invoice_reference: str
    vat_basis: str
    due_date: date | None
    payable_irr: str
    outstanding_irr: str | None
    posted_at: datetime | None
    lines: list[_LineEvidence]
    entries: tuple[EntryRecord, ...]
    vat_irr: str | None = None
    vat_original_amount: str | None = None
    nonrecoverable_vat_irr: str | None = None
    linked_cost_journals: tuple[dict, ...] = ()
    nonrecoverable_vat_line_ids: tuple[uuid.UUID, ...] = ()
    currency_code: str | None = None
    original_amount: str | None = None
    open_original_amount: str | None = None
    rate_irr: str | None = None
    rate_source: str | None = None
    rate_version: str | None = None
    rate_effective_date: str | None = None
    number: str | None = None


@dataclass(frozen=True)
class _MatchedLine:
    quantity: Decimal
    layer: PurchaseReceiptLayer
    credit: JournalLine

    def evidence(self, value: Decimal) -> _MatchEvidence:
        return {
            "receipt_id": str(self.layer.receipt_id),
            "receipt_line_id": str(self.layer.receipt_line_id),
            "receipt_journal_id": str(self.credit.journal_id),
            "receipt_journal_version": self.credit.version,
            "credit_position": self.credit.position,
            "quantity": money(self.quantity),
            "cleared_irr": money(value),
        }


@dataclass(frozen=True)
class _InvoiceLine:
    line: TradeDocumentLine
    order_line: TradeOrderLine
    matches: tuple[_MatchedLine, ...]
    allocations: tuple[Decimal, ...]

    @property
    def net(self) -> int:
        if self.order_line.asset_category_id:
            return int(self.line.quantity * self.line.unit_price_irr)
        return sum(int(amount) for amount in self.allocations)

    def evidence(self) -> _LineEvidence:
        evidence: _LineEvidence = {
            "invoice_line_id": str(self.line.id),
            "item_name": self.order_line.item_name,
            "unit": self.order_line.unit,
            "quantity": money(self.line.quantity),
            "net_irr": str(self.net),
            "matches": [
                match.evidence(amount)
                for match, amount in zip(self.matches, self.allocations, strict=True)
            ],
        }
        if self.order_line.asset_category_id:
            evidence["asset_category_id"] = str(self.order_line.asset_category_id)
        return evidence


@dataclass(frozen=True)
class _Accounts:
    payable: ChartAccount
    payable_role_version: int
    clearing: dict[uuid.UUID, ChartAccount]

    def evidence(self) -> dict[str, object]:
        return {
            "payable": {
                "account_id": str(self.payable.id),
                "account_version": self.payable.version,
                "role_version": self.payable_role_version,
            },
            "clearing": {
                str(account_id): account.version for account_id, account in self.clearing.items()
            },
        }


def _invoice_source(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    *,
    write: bool = False,
) -> tuple[TradeOrder, TradeDocument]:
    access.require("journals", "view")
    query = select(Company.profile).where(
        Company.id == access.company_id, Company.status == "active"
    )
    if session.scalar(query.with_for_update(read=True) if write else query) != "commercial":
        raise NotFoundError("commercial purchase invoice not found")
    order, invoice = documents.get_document(
        session,
        access,
        kind="purchase",
        order_id=order_id,
        document_type="invoice",
        document_id=invoice_id,
    )
    if invoice.warehouse_id is not None:
        access.require("inventory", "view")
    return order, invoice


def _validated_source(
    session: Session, access: CompanyAccess, order: TradeOrder, invoice: TradeDocument
) -> dict[str, str | None]:
    warehouse = (
        documents.get_active_warehouse(session, access, invoice.warehouse_id)
        if invoice.warehouse_id is not None
        else None
    )
    effective_branch = (
        warehouse.branch_id if warehouse and warehouse.branch_id is not None else order.branch_id
    )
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
        field_name="supplier_id",
        branch_id=invoice.branch_id,
    )
    return {
        "invoice_id": str(invoice.id),
        "order_id": str(order.id),
        **orders.contract_evidence(order),
        **documents.invoice_rate_evidence(session, invoice),
        "supplier_id": str(order.counterparty_id),
        "supplier_name": order.counterparty_name,
        "document_date": invoice.document_date.isoformat(),
        "warehouse_id": str(warehouse.id) if warehouse else None,
        "warehouse_branch_id": str(warehouse.branch_id)
        if warehouse and warehouse.branch_id is not None
        else None,
        "branch_id": str(invoice.branch_id) if invoice.branch_id is not None else None,
    }


def _require_unique_reference(
    session: Session, order: TradeOrder, invoice_id: uuid.UUID, reference_key: str
) -> None:
    # The supplier reference is shared by invoices on any of the supplier's orders.
    lock_key = f"didban.trade.invoice:{order.company_id}:{order.counterparty_id}:{reference_key}"
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:reference, 0))"),
        {"reference": lock_key},
    )
    existing = session.scalar(
        select(PurchaseInvoicePayable.invoice_id).where(
            PurchaseInvoicePayable.company_id == order.company_id,
            PurchaseInvoicePayable.supplier_id == order.counterparty_id,
            PurchaseInvoicePayable.reference_key == reference_key,
            PurchaseInvoicePayable.invoice_id != invoice_id,
        )
    )
    if existing is not None:
        raise ConflictError(
            "supplier invoice reference already used", field_name="invoice_reference"
        )


def _match_rows(
    session: Session, invoice: TradeDocument, invoice_line_ids: set[uuid.UUID]
) -> list[tuple[TradeDocumentMatch, PurchaseReceiptLayer | None, JournalVersion | None]]:
    query = (
        select(TradeDocumentMatch, PurchaseReceiptLayer, JournalVersion)
        .join(
            PurchaseReceiptLayer,
            and_(
                PurchaseReceiptLayer.company_id == TradeDocumentMatch.company_id,
                PurchaseReceiptLayer.receipt_line_id == TradeDocumentMatch.movement_line_id,
                PurchaseReceiptLayer.order_id == invoice.order_id,
                PurchaseReceiptLayer.warehouse_id == invoice.warehouse_id,
                PurchaseReceiptLayer.order_line_id == TradeDocumentMatch.order_line_id,
                PurchaseReceiptLayer.branch_id.is_not_distinct_from(invoice.branch_id),
            ),
            isouter=True,
        )
        .join(
            Journal,
            and_(
                Journal.company_id == PurchaseReceiptLayer.company_id,
                Journal.id == PurchaseReceiptLayer.journal_id,
                Journal.purchase_receipt_id == PurchaseReceiptLayer.receipt_id,
                Journal.posted_at.is_not(None),
            ),
            isouter=True,
        )
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == Journal.company_id,
                JournalVersion.journal_id == Journal.id,
                JournalVersion.version == Journal.current_version,
            ),
            isouter=True,
        )
        .where(
            TradeDocumentMatch.company_id == invoice.company_id,
            TradeDocumentMatch.invoice_line_id.in_(invoice_line_ids),
        )
        .order_by(TradeDocumentMatch.invoice_line_id, TradeDocumentMatch.movement_line_id)
    )
    return list(session.execute(query).tuples())


def _receipt_credits(
    session: Session,
    company_id: uuid.UUID,
    matches: Sequence[
        tuple[TradeDocumentMatch, PurchaseReceiptLayer | None, JournalVersion | None]
    ],
) -> dict[tuple[uuid.UUID, int, int], JournalLine]:
    versions = {
        (revision.journal_id, revision.version)
        for _, _, revision in matches
        if revision is not None
    }
    if not versions:
        return {}
    query = select(JournalLine).where(
        JournalLine.company_id == company_id,
        tuple_(JournalLine.journal_id, JournalLine.version).in_(versions),
        JournalLine.side == "credit",
        JournalLine.is_replacement.is_(False),
    )
    return {
        (credit.journal_id, credit.version, credit.position): credit
        for credit in session.scalars(query)
    }


def _allocated_prior(
    session: Session, company_id: uuid.UUID, receipt_line_ids: set[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    query = (
        select(
            PurchaseInvoiceAllocation.receipt_line_id, func.sum(PurchaseInvoiceAllocation.quantity)
        )
        .where(
            PurchaseInvoiceAllocation.company_id == company_id,
            PurchaseInvoiceAllocation.receipt_line_id.in_(receipt_line_ids),
        )
        .group_by(PurchaseInvoiceAllocation.receipt_line_id)
    )
    return dict(session.execute(query).tuples().all())


_ReceiptMatch = tuple[TradeDocumentMatch, PurchaseReceiptLayer | None, JournalVersion | None]


@dataclass(frozen=True, slots=True)
class _MatchingEvidence:
    lines: list[tuple[TradeDocumentLine, TradeOrderLine]]
    matches: dict[uuid.UUID, list[_ReceiptMatch]]
    credits: dict[tuple[uuid.UUID, int, int], JournalLine]
    allocated: dict[uuid.UUID, Decimal]


def _matching_evidence(session: Session, invoice: TradeDocument) -> _MatchingEvidence:
    source_lines = documents.document_lines(session, invoice)
    matches = _match_rows(session, invoice, {line.id for line, _ in source_lines})
    credits = _receipt_credits(session, invoice.company_id, matches)
    prior = _allocated_prior(
        session, invoice.company_id, {match.movement_line_id for match, _, _ in matches}
    )
    by_line: defaultdict[uuid.UUID, list[_ReceiptMatch]] = defaultdict(list)
    for row in matches:
        by_line[row[0].invoice_line_id].append(row)
    return _MatchingEvidence(source_lines, by_line, credits, prior)


def _planned_lines(
    session: Session,
    order: TradeOrder,
    invoice: TradeDocument,
    *,
    evidence: _MatchingEvidence | None = None,
) -> tuple[_InvoiceLine, ...]:
    evidence = evidence or _matching_evidence(session, invoice)
    sources: list[tuple[_MatchedLine, ...]] = []
    inputs: list[InvoiceLineInput] = []
    for index, (line, order_line) in enumerate(evidence.lines):
        if order_line.asset_category_id is not None:
            sources.append(())
            continue
        supplier_matches = _resolve_matches(
            evidence.matches.get(line.id, []),
            invoice,
            order.counterparty_id,
            evidence.credits,
            index,
        )
        sources.append(supplier_matches)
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
                        match.layer.receipt_line_id,
                        match.quantity,
                        match.layer.quantity,
                        match.layer.value_irr,
                        evidence.allocated.get(match.layer.receipt_line_id, Decimal(0)),
                    )
                    for match in supplier_matches
                ),
            )
        )
    allocations = iter(calculate_invoice_allocations(inputs, movement="receipt"))
    return tuple(
        _InvoiceLine(
            line, order_line, line_matches,
            () if order_line.asset_category_id else next(allocations),
        )
        for (line, order_line), line_matches in zip(evidence.lines, sources, strict=True)
    )


def _resolve_matches(
    rows: Sequence[tuple[TradeDocumentMatch, PurchaseReceiptLayer | None, JournalVersion | None]],
    invoice: TradeDocument,
    supplier_id: uuid.UUID,
    credits: dict[tuple[uuid.UUID, int, int], JournalLine],
    index: int,
) -> tuple[_MatchedLine, ...]:
    result = []
    for match_index, (match, layer, revision) in enumerate(rows):
        field = f"lines.{index}.matches.{match_index}.document_line_id"
        if layer is None or revision is None:
            raise InvalidInputError(
                "match a posted receipt in the same warehouse and branch", field_name=field
            )
        if layer.document_date > invoice.document_date:
            raise InvalidInputError(
                "invoice date precedes a matched receipt", field_name="document_date"
            )
        credit = posted_receipt_entry(layer, revision, credits, "credit")
        if credit is None or any(
            detail is not None and detail != supplier_id
            for detail in (credit.detail1_id, credit.detail2_id)
        ):
            raise InvalidInputError(
                "posted receipt clearing evidence is unavailable", field_name=field
            )
        result.append(_MatchedLine(match.quantity, layer, credit))
    return tuple(result)


def _account_mappings(
    session: Session, access: CompanyAccess, lines: Sequence[_InvoiceLine]
) -> _Accounts:
    chart.lock_chart(session, access.company_id, for_posting=True)
    mapping = session.get(
        ChartAccountRole,
        (access.company_id, _PAYABLE_ROLE),
        with_for_update={"read": True},
        populate_existing=True,
    )
    clearing_ids = {match.credit.account_id for line in lines for match in line.matches}
    account_ids = clearing_ids | ({mapping.account_id} if mapping is not None else set())
    accounts = get_accounts(session, access, account_ids)
    payable = accounts.get(mapping.account_id) if mapping is not None else None
    if (
        mapping is None
        or payable is None
        or not payable.is_active
        or payable.level != "subsidiary"
        or payable.normal_balance != "credit"
        or payable.code.startswith("9")
        or payable.id in clearing_ids
        or "counterparty" not in (payable.detail1_type, payable.detail2_type)
        or (payable.detail1_required and payable.detail1_type != "counterparty")
        or (payable.detail2_required and payable.detail2_type != "counterparty")
    ):
        raise InvalidInputError(
            "configure an active trade payable account with a supplier detail",
            field_name="account_mapping",
        )
    clearing = {
        account_id: account
        for account_id, account in accounts.items()
        if account_id in clearing_ids
    }
    if clearing.keys() != clearing_ids or any(
        not account.is_active for account in clearing.values()
    ):
        raise InvalidInputError(
            "a receipt clearing account is unavailable", field_name="account_mapping"
        )
    return _Accounts(payable, mapping.version, clearing)


def _journal_lines(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    lines: Sequence[_InvoiceLine],
    accounts: _Accounts,
    vat: invoice_vat.Vat,
    purchase_costs: tuple[receipt_costs.LayerCost, ...],
) -> tuple[tuple[LineInput, ...], dict[str, purchases.AssetDebit]]:
    debit_values: dict[LedgerLeg, int] = defaultdict(int)
    for line in lines:
        for match, value in zip(line.matches, line.allocations, strict=True):
            debit_values[LedgerLeg.from_line(match.credit)] += int(value)
    payable = accounts.payable
    supplier_key = LedgerLeg(
        payable.id,
        order.counterparty_id if payable.detail1_type == "counterparty" else None,
        order.counterparty_id if payable.detail2_type == "counterparty" else None,
    )
    result = [
        entry
        for key, value in debit_values.items()
        for entry in key.whole_rial_lines(value, "debit")
    ]
    asset_entries, assets = purchases.debits(
        session, access, order, [(line.line, line.order_line) for line in lines],
        vat.evidence, first_position=len(result) + 1,
    )
    result.extend(asset_entries)
    if any(
        line.account_id in {key.account_id for key in (*debit_values, supplier_key)}
        for line in vat.lines
    ):
        raise InvalidInputError("use a separate input VAT account", field_name="account_mapping")
    costs = receipt_costs.journal_lines(purchase_costs)
    other_accounts = {key.account_id for key in (*debit_values, supplier_key, *vat.lines)}
    if any(entry.account_id in other_accounts for entry in costs):
        raise InvalidInputError("use separate purchase cost accounts", field_name="account_mapping")
    result.extend(vat.lines)
    result.extend(costs)
    payable_total = sum(line.net for line in lines) + vat.total
    result.extend(supplier_key.whole_rial_lines(payable_total, "credit"))
    if len(result) > MAX_LINES:
        raise InvalidInputError("invoice requires too many journal lines", field_name="lines")
    return tuple(result), assets


def _evidence(record: journals.JournalRecord) -> _Operation:
    if not record.revision.operation:
        raise ConflictError("invoice journal is missing its review evidence", field_name="version")
    return cast(_Operation, record.revision.operation)


def _posting_record(
    session: Session, invoice_id: uuid.UUID, record: journals.JournalRecord
) -> PostingRecord:
    evidence = _evidence(record)
    posted = record.journal.posted_at is not None
    payable = (
        session.get(PurchaseInvoicePayable, (record.journal.company_id, invoice_id))
        if posted
        else None
    )
    if posted and payable is None:
        raise RuntimeError("posted invoice is missing its payable")
    due_date = evidence["due_date"]
    vat = evidence.get("vat", {})
    capitalized = invoice_vat.capitalized_amount(vat)
    source = evidence["source"]
    open_original = None
    if payable and payable.original_amount is not None:
        ids = [invoice_id]
        settled = settled_amounts(
            session, payable.company_id, ids, direction="payment", original_currency=True
        )
        credited = credited_amounts(
            session, payable.company_id, ids, direction="payment", original_currency=True
        )
        with localcontext(prec=65):
            open_original = money(
                payable.original_amount - settled.get(invoice_id, 0) - credited.get(invoice_id, 0)
            )
    return PostingRecord(
        invoice_id=invoice_id,
        journal_id=record.id,
        journal_number=record.journal.number,
        number=(record.journal.approval or {}).get("source_number"),
        version=record.version,
        digest=record.digest,
        status="posted" if posted else "draft",
        supplier_name=evidence["source"]["supplier_name"] or "",
        invoice_reference=evidence["invoice_reference"],
        vat_basis=evidence["vat_basis"],
        due_date=date.fromisoformat(due_date) if due_date is not None else None,
        payable_irr=evidence["payable_irr"],
        currency_code=source.get("currency_code"),
        original_amount=evidence.get(
            "payable_original_amount", source.get("original_currency_amount")
        ),
        open_original_amount=open_original,
        rate_irr=source.get("rate_irr"),
        rate_source=source.get("rate_source"),
        rate_version=source.get("rate_version"),
        rate_effective_date=source.get("rate_effective_date"),
        vat_irr=evidence.get("vat", {}).get("total_irr"),
        vat_original_amount=vat.get("total_original"),
        nonrecoverable_vat_irr=str(capitalized) if capitalized else None,
        nonrecoverable_vat_line_ids=tuple(
            uuid.UUID(line["invoice_line_id"])
            for line in vat.get("lines", ())
            if int(line["amount_irr"])
            and invoice_vat.is_capitalized_line(vat, line["invoice_line_id"])
        ),
        outstanding_irr=money(outstanding(session, payable)) if payable is not None else None,
        posted_at=record.journal.posted_at,
        linked_cost_journals=tuple(evidence.get("linked_cost_journals", ())),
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
    record = journals.purchase_invoice_detail(session, access, invoice_id)
    return _posting_record(session, invoice_id, record) if record is not None else None


@dataclass(frozen=True, slots=True)
class ReceiptMatchReview:
    receipt_line_id: uuid.UUID
    requested_quantity: Decimal
    posted_receipt_id: uuid.UUID | None
    receipt_date: date | None
    received_quantity: Decimal | None
    received_value_irr: Decimal | None
    posted_allocated_quantity: Decimal | None


@dataclass(frozen=True, slots=True)
class InvoiceLineReview:
    invoice_line_id: uuid.UUID
    order_line_id: uuid.UUID
    quantity: Decimal
    ordered_quantity: Decimal
    unit_price_irr: Decimal | None
    order_unit_price_irr: Decimal
    matches: tuple[ReceiptMatchReview, ...]


@dataclass(frozen=True, slots=True)
class MatchReview:
    invoice_id: uuid.UUID
    order_id: uuid.UUID
    match_status: Literal["matched", "needs_review", "posted", "withdrawn"]
    blocking_field: str | None
    blocking_reason: str | None
    lines: tuple[InvoiceLineReview, ...]


def _review_receipt(
    match: _ReceiptMatch,
    allocated: dict[uuid.UUID, Decimal],
) -> ReceiptMatchReview:
    source, posted, revision = match
    layer = posted if revision is not None else None
    return ReceiptMatchReview(
        source.movement_line_id,
        source.quantity,
        layer.receipt_id if layer is not None else None,
        layer.document_date if layer is not None else None,
        layer.quantity if layer is not None else None,
        layer.value_irr if layer is not None else None,
        allocated.get(layer.receipt_line_id, Decimal(0)) if layer is not None else None,
    )


def match_review(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
) -> MatchReview:
    order, invoice = _invoice_source(session, access, order_id, invoice_id)
    documents.lock_order_documents(session, access.company_id, order.id)
    evidence = _matching_evidence(session, invoice)
    status: Literal["matched", "needs_review", "posted", "withdrawn"] = "matched"
    field, reason = None, None
    key = (access.company_id, invoice.id)
    withdrawal = session.get(PurchaseInvoiceWithdrawal, key)
    if withdrawal is not None:
        status, reason = "withdrawn", withdrawal.reason
    elif session.get(PurchaseInvoicePayable, key) is not None:
        status = "posted"
    else:
        try:
            _planned_lines(session, order, invoice, evidence=evidence)
        except InvalidInputError as exc:
            status, field, reason = "needs_review", exc.field_name, str(exc)
    return MatchReview(
        invoice.id,
        order.id,
        status,
        field,
        reason,
        tuple(
            InvoiceLineReview(
                line.id,
                order_line.id,
                line.quantity,
                order_line.quantity,
                line.unit_price_irr,
                order_line.unit_price_irr,
                tuple(
                    _review_receipt(row, evidence.allocated)
                    for row in evidence.matches.get(line.id, [])
                ),
            )
            for line, order_line in evidence.lines
        ),
    )


def withdraw(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    version: int,
    reason: str,
) -> PurchaseInvoiceWithdrawal:
    access = orders.lock_current_membership(session, access)
    access.require("purchasing", "approve")
    order, invoice = _invoice_source(session, access, order_id, invoice_id)
    documents.lock_order_documents(session, access.company_id, order.id)
    if invoice.version != version:
        raise ConflictError("purchase invoice version changed", field_name="version")
    evidence = required_text(reason, "reason", maximum=500)
    key = (access.company_id, invoice.id)
    existing = session.get(PurchaseInvoiceWithdrawal, key)
    if existing is not None:
        if existing.withdrawn_by != access.actor.user_id or existing.reason != evidence:
            raise ConflictError("purchase invoice was already withdrawn")
        return existing
    journal = journals.purchase_invoice_detail(session, access, invoice.id)
    if journal is not None and journal.journal.posted_at is not None:
        raise ConflictError("posted purchase invoice requires a linked correction")
    row = PurchaseInvoiceWithdrawal(
        company_id=access.company_id,
        invoice_id=invoice.id,
        reason=evidence,
        withdrawn_by=access.actor.user_id,
    )
    session.add(row)
    record_audit(
        session, access, event="purchase_invoice.withdrawn", detail={"id": str(invoice.id)}
    )
    session.flush()
    return row


def _require_active_invoice(session: Session, invoice: TradeDocument) -> None:
    if session.get(PurchaseInvoiceWithdrawal, (invoice.company_id, invoice.id)) is not None:
        raise ConflictError("the purchase invoice was withdrawn", field_name="version")


def _capitalized_vat_costs(
    session: Session,
    access: CompanyAccess,
    invoice: TradeDocument,
    lines: list[_LineEvidence],
    vat: dict,
    *,
    approving: bool,
) -> tuple[receipt_costs.LayerCost, ...]:
    if not vat.get("capitalized"):
        return ()
    access.require("tax", "approve" if approving else "view")
    taxes = {
        row["invoice_line_id"]: int(row["amount_irr"])
        for row in vat["lines"]
        if invoice_vat.is_capitalized_line(vat, row["invoice_line_id"])
    }
    shares: dict[uuid.UUID, int] = defaultdict(int)
    for line in lines:
        tax = taxes.get(line["invoice_line_id"], 0)
        if tax and line["matches"]:
            matches = sorted(line["matches"], key=lambda match: match["receipt_line_id"])
            allocated = receipt_costs.apportioned(
                tax,
                [Decimal(match["cleared_irr"]) for match in matches],
            )
            for match, amount in zip(matches, allocated, strict=True):
                shares[uuid.UUID(match["receipt_line_id"])] += amount
    if not shares:
        return ()
    access.require("inventory", "view")
    access.require("inventory", "approve" if approving else "create")
    return receipt_costs.plan(
        session,
        access,
        day=invoice.document_date,
        branch_id=invoice.branch_id,
        shares=shares,
        linked=True,
    )


@dataclass(frozen=True)
class ServiceLineInput:
    item_id: uuid.UUID
    quantity: str
    unit_price_irr: str | None
    account_id: uuid.UUID
    unit_price_currency: str | None = field(default=None, repr=False)


def create_service_invoice(
    session: Session,
    access: CompanyAccess,
    *,
    request_key: str,
    day: date,
    branch_id: uuid.UUID | None,
    supplier_id: uuid.UUID,
    lines: tuple[ServiceLineInput, ...],
    review: PreparationInput,
    currency: documents.DraftInput | None = None,
) -> tuple[uuid.UUID, PostingRecord]:
    access = orders.lock_current_membership(session, access)
    access.require("purchasing", "create")
    access.require("journals", "create")
    access.require("journals", "view")
    access.require("chart_of_accounts", "view")
    if review.version is not None:
        raise InvalidInputError(
            "new service invoice requires an initial review", field_name="version"
        )
    currency = currency or documents.DraftInput(day, None, ())
    if currency.currency_code is None and review.expected_vat_original is not None:
        raise InvalidInputError(
            "original VAT requires a foreign invoice", field_name="expected_vat_original"
        )
    for index, line in enumerate(lines):
        if currency.currency_code is None and line.unit_price_currency is not None:
            raise InvalidInputError(
                "foreign price requires a currency", field_name=f"lines.{index}.unit_price_currency"
            )
        if currency.currency_code is not None and line.unit_price_irr is not None:
            raise InvalidInputError(
                "foreign price must be entered in its currency",
                field_name=f"lines.{index}.unit_price_irr",
            )
    prepared = documents._prepare_lines(
        documents.DraftInput(
            day,
            None,
            tuple(
                documents.LineInput(
                    line.item_id,
                    line.quantity,
                    line.unit_price_irr,
                    unit_price_currency=line.unit_price_currency,
                )
                for line in lines
            ),
            currency.currency_code,
            currency.rate_effective_date,
            currency.rate_version,
            currency.rate_irr,
            currency.rate_source,
        ),
        "invoice",
    )
    rate, original_total = documents._validate_currency_rate(
        session, access, currency, "invoice", prepared
    )
    request_material = (
        (lines, review)
        if rate is None
        else (lines, review, currency, tuple(line.unit_price_currency for line in lines),
              review.expected_vat_original)
    )
    request_hash = digest(request_material)
    order_record = orders.create_draft(
        session,
        access,
        kind="purchase",
        request_key="service:" + required_text(request_key, "idempotency_key", maximum=100),
        draft=orders.OrderDraftInput(
            day,
            branch_id,
            supplier_id,
            tuple(
                orders.OrderLineInput(
                    line.item_id, money(value.quantity), money(value.unit_price_irr)
                )
                for line, value in zip(lines, prepared, strict=True)
            ),
        ),
        service_invoice_digest=request_hash,
    )
    order = orders.get_order(session, access, kind="purchase", order_id=order_record.summary.id)
    existing = session.scalar(
        select(TradeDocument).where(
            TradeDocument.company_id == access.company_id,
            TradeDocument.order_id == order.id,
        )
    )
    if existing is not None:
        record = get_posting(session, access, order_id=order.id, invoice_id=existing.id)
        if record is None:
            raise ConflictError("service invoice evidence is incomplete")
        return order.id, record
    invoice = TradeDocument(
        company_id=access.company_id,
        id=uuid.uuid4(),
        order_id=order.id,
        document_type="invoice",
        document_date=day,
        warehouse_id=None,
        warehouse_name="خدمات",
        branch_id=branch_id,
        version=1,
        status="draft",
        request_key="service-invoice",
        request_digest=request_hash,
        created_by=access.actor.user_id,
        currency_code=rate.currency_code if rate else None,
        rate_effective_date=rate.effective_date if rate else None,
        rate_version=rate.version if rate else None,
        rate_irr=rate.rate_irr if rate else None,
        rate_source=rate.source if rate else None,
        original_currency_amount=original_total,
    )
    documents._save_document(
        session,
        invoice,
        "invoice",
        tuple(
            documents._PreparedLine(
                line.id, value.quantity, value.unit_price_irr, value.unit_price_currency, (), None
            )
            for line, value in zip(order_record.lines, prepared, strict=True)
        ),
        service_accounts=tuple(line.account_id for line in lines),
    )
    return order.id, prepare(
        session, access, order_id=order.id, invoice_id=invoice.id, review=review
    )


def _service_lines(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    invoice: TradeDocument,
    vat: invoice_vat.Vat | None = None,
) -> tuple[list[_LineEvidence], dict[str, object], tuple[LineInput, ...]]:
    payable = _account_mappings(session, access, ())
    rows = documents.document_lines(session, invoice)
    selected = {line.service_account_id for line, _ in rows}
    accounts = get_accounts(session, access, selected - {None})
    roles = set(
        session.scalars(
            select(ChartAccountRole.account_id).where(
                ChartAccountRole.company_id == access.company_id,
                ChartAccountRole.account_id.in_(selected),
                ChartAccountRole.role.not_in(("prepaid_expense", "asset_under_construction")),
            )
        )
    )
    amounts: dict[LedgerLeg, int] = defaultdict(int)
    evidence: list[_LineEvidence] = []
    mappings = payable.evidence()
    mappings["services"] = {}
    for line, ordered in rows:
        account = accounts.get(line.service_account_id)
        if (
            account is None
            or account.id in roles
            or not account.is_active
            or account.level != "subsidiary"
            or account.normal_balance != "debit"
            or account.code[0] not in "1278"
            or account.id == payable.payable.id
            or (account.detail1_required and account.detail1_type != "counterparty")
            or (account.detail2_required and account.detail2_type != "counterparty")
        ):
            raise InvalidInputError(
                "select an applicable expense or asset account for services",
                field_name="service_account_id",
            )
        with localcontext(prec=65):
            net = line.quantity * line.unit_price_irr
        if net <= 0 or net != net.to_integral_value():
            raise InvalidInputError(
                "service line requires a positive whole rial amount", field_name="lines"
            )
        evidence.append(
            {
                "invoice_line_id": str(line.id),
                "item_name": ordered.item_name,
                "unit": ordered.unit,
                "quantity": money(line.quantity),
                "net_irr": money(net),
                "matches": [],
            }
        )
        mappings["services"][str(line.id)] = {
            "account_id": str(account.id),
            "version": account.version,
        }
        key = LedgerLeg(
            account.id,
            order.counterparty_id if account.detail1_type == "counterparty" else None,
            order.counterparty_id if account.detail2_type == "counterparty" else None,
        )
        nonrecoverable = 0
        if vat and invoice_vat.is_capitalized_line(vat.evidence, str(line.id)):
            nonrecoverable = next(
                int(row["amount_irr"])
                for row in vat.evidence["lines"]
                if row["invoice_line_id"] == str(line.id)
            )
        amounts[key] += int(net) + nonrecoverable
    debit = tuple(
        entry for key, amount in amounts.items() for entry in key.whole_rial_lines(amount, "debit")
    )
    credit = LedgerLeg(
        payable.payable.id,
        order.counterparty_id if payable.payable.detail1_type == "counterparty" else None,
        order.counterparty_id if payable.payable.detail2_type == "counterparty" else None,
    )
    total = sum(int(line["net_irr"]) for line in evidence) + (vat.total if vat else 0)
    if total > _MAX_PAYABLE_RIAL:
        raise InvalidInputError("invoice exceeds the payable amount limit", field_name="lines")
    return (
        evidence,
        mappings,
        debit + (vat.lines if vat else ()) + tuple(credit.whole_rial_lines(total, "credit")),
    )


def _prepare_service(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    invoice: TradeDocument,
    review: PreparationInput,
) -> PostingRecord:
    reference = required_text(review.invoice_reference, "invoice_reference", maximum=MAX_REFERENCE)
    basis = required_text(review.vat_basis, "vat_basis", maximum=MAX_VAT_BASIS)
    reference_key = invoice_reference_key(reference)
    _require_unique_reference(session, order, invoice.id, reference_key)
    source = _validated_source(session, access, order, invoice)
    lines, _, _ = _service_lines(session, access, order, invoice)
    net = {line["invoice_line_id"]: int(line["net_irr"]) for line in lines}
    expected_vat = review.expected_vat_irr
    if review.expected_vat_original is not None:
        if invoice.currency_code is None:
            raise InvalidInputError(
                "original VAT requires a foreign invoice", field_name="expected_vat_original"
            )
        with localcontext(prec=65):
            converted = review.expected_vat_original * invoice.rate_irr
        if converted != converted.to_integral_value() or (
            expected_vat is not None and expected_vat != converted
        ):
            raise InvalidInputError(
                "VAT must match the exact rial conversion", field_name="expected_vat_original"
            )
        expected_vat = converted
    vat = invoice_vat.plan(
        session,
        access,
        invoice,
        "purchase",
        net,
        expected=expected_vat,
        no_vat_confirmed=review.no_vat_confirmed,
        recoverable=review.recoverable_vat_confirmed,
        nonrecoverable=review.nonrecoverable_vat_confirmed,
        nonrecoverable_line_ids=review.nonrecoverable_vat_line_ids,
    )
    lines, mapping, entries = _service_lines(session, access, order, invoice, vat)
    foreign_evidence = {}
    if invoice.currency_code is not None:
        with localcontext(prec=65):
            gross = invoice.original_currency_amount + Decimal(
                vat.evidence.get("total_original", "0")
            )
        if gross >= Decimal("1e20"):
            raise InvalidInputError("original payable exceeds the amount limit", field_name="lines")
        foreign_evidence = {"payable_original_amount": money(gross)}
    record = journals.prepare_purchase_invoice(
        session,
        access,
        invoice_id=invoice.id,
        expected_version=review.version,
        draft=DraftInput(
            invoice.document_date, invoice.branch_id, f"فاکتور خرید خدمات {reference}", entries
        ),
        operation={
            "policy": {"scope": "service_purchase"},
            **foreign_evidence,
            "source": source,
            "invoice_reference": reference,
            "reference_key": reference_key,
            "vat_basis": basis,
            "no_vat_confirmed": review.no_vat_confirmed,
            **({"vat": vat.evidence} if vat.evidence else {}),
            "due_date": review.due_date.isoformat() if review.due_date else None,
            "account_mappings": mapping,
            "payable_irr": str(sum(net.values()) + vat.total),
            "lines": lines,
        },
    )
    return _posting_record(session, invoice.id, record)


def _post_service(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    invoice: TradeDocument,
    record: journals.JournalRecord,
    approved_digest: str,
    version: int,
) -> PostingRecord:
    evidence = _evidence(record)
    _require_unique_reference(session, order, invoice.id, evidence["reference_key"])
    source = _validated_source(session, access, order, invoice)
    if invoice.currency_code is not None:
        lock_invoices_book(session, access.company_id)
    posted = journals.post(
        session,
        access,
        journal_id=record.id,
        version=version,
        approved_digest=approved_digest,
        purchase_invoice_id=invoice.id,
    )
    lines, mappings, _ = _service_lines(session, access, order, invoice)
    if (
        source != evidence["source"]
        or lines != evidence["lines"]
        or mappings != evidence["account_mappings"]
    ):
        raise ConflictError("invoice review evidence changed", field_name="version")
    invoice_vat.verify(
        session,
        access,
        invoice,
        "purchase",
        evidence.get("vat"),
        {row["invoice_line_id"]: int(row["net_irr"]) for row in lines},
    )
    _record_payable(session, order, invoice, posted.id, evidence)
    return _posting_record(session, invoice.id, posted)


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    review: PreparationInput,
) -> PostingRecord:
    access = orders.lock_current_membership(session, access)
    access.require("purchasing", "create")
    access.require("journals", "create")
    order, invoice = _invoice_source(session, access, order_id, invoice_id, write=True)
    documents.lock_order_documents(session, access.company_id, order.id)
    _require_active_invoice(session, invoice)
    current = journals.purchase_invoice_detail(session, access, invoice.id)
    if current is not None and current.journal.posted_at is not None:
        raise ConflictError("purchase invoice is already posted", field_name="version")
    if order.is_service:
        return _prepare_service(session, access, order, invoice, review)
    if review.expected_vat_original is not None:
        raise InvalidInputError(
            "original VAT is supported for foreign service invoices",
            field_name="expected_vat_original"
        )
    reference = required_text(review.invoice_reference, "invoice_reference", maximum=MAX_REFERENCE)
    basis = required_text(review.vat_basis, "vat_basis", maximum=MAX_VAT_BASIS)
    reference_key = invoice_reference_key(reference)
    _require_unique_reference(session, order, invoice.id, reference_key)
    source = _validated_source(session, access, order, invoice)
    lines = _planned_lines(session, order, invoice)
    if review.nonrecoverable_vat_confirmed or review.nonrecoverable_vat_line_ids:
        receipt_costs.lock_receipt_stock(
            session,
            access.company_id,
            {match.layer.receipt_line_id for line in lines for match in line.matches},
        )
    accounts = _account_mappings(session, access, lines)
    line_evidence = [line.evidence() for line in lines]
    net = {line["invoice_line_id"]: int(line["net_irr"]) for line in line_evidence}
    vat = invoice_vat.plan(
        session,
        access,
        invoice,
        "purchase",
        net,
        expected=review.expected_vat_irr,
        no_vat_confirmed=review.no_vat_confirmed,
        recoverable=review.recoverable_vat_confirmed,
        nonrecoverable=review.nonrecoverable_vat_confirmed,
        nonrecoverable_line_ids=review.nonrecoverable_vat_line_ids,
    )
    costs = _capitalized_vat_costs(
        session,
        access,
        invoice,
        line_evidence,
        vat.evidence,
        approving=False,
    )
    reclassifications = purchase_cost_reclassification.drafts(
        session, access, costs, invoice.branch_id, invoice.document_date
    )
    linked = purchase_cost_reclassification.prepare(
        session, access, "purchase_invoice", invoice.id, reclassifications
    )
    payable = sum(net.values()) + vat.total
    if payable > _MAX_PAYABLE_RIAL:
        raise InvalidInputError("invoice exceeds the payable amount limit", field_name="lines")
    entries, assets = _journal_lines(session, access, order, lines, accounts, vat, costs)
    record = journals.prepare_purchase_invoice(
        session,
        access,
        invoice_id=invoice.id,
        expected_version=review.version,
        draft=DraftInput(
            invoice.document_date,
            invoice.branch_id,
            f"فاکتور خرید {reference}",
            entries,
        ),
        operation={
            "policy": {
                **_POLICY,
                "scope": "domestic_irr_reviewed_vat",
            }
            if vat.evidence
            else _POLICY,
            "source": source,
            "no_vat_confirmed": review.no_vat_confirmed,
            **({"vat": vat.evidence} if vat.evidence else {}),
            **({"purchase_costs": [cost.evidence() for cost in costs]} if costs else {}),
            **({"linked_cost_journals": linked} if linked else {}),
            "invoice_reference": reference,
            "reference_key": reference_key,
            "vat_basis": basis,
            "due_date": review.due_date.isoformat() if review.due_date is not None else None,
            "account_mappings": accounts.evidence(),
            **({"assets": assets} if assets else {}),
            "payable_irr": str(payable),
            "lines": line_evidence,
        },
    )
    return _posting_record(session, invoice.id, record)


def _record_payable(
    session: Session,
    order: TradeOrder,
    invoice: TradeDocument,
    journal_id: uuid.UUID,
    evidence: _Operation,
) -> None:
    due_date = evidence["due_date"]
    session.add(
        PurchaseInvoicePayable(
            company_id=invoice.company_id,
            invoice_id=invoice.id,
            order_id=order.id,
            supplier_id=order.counterparty_id,
            journal_id=journal_id,
            invoice_reference=evidence["invoice_reference"],
            reference_key=evidence["reference_key"],
            due_date=date.fromisoformat(due_date) if due_date is not None else None,
            amount_irr=Decimal(evidence["payable_irr"]),
            currency_code=invoice.currency_code,
            original_amount=Decimal(evidence["payable_original_amount"])
            if "payable_original_amount" in evidence else invoice.original_currency_amount,
            carrying_rate_irr=invoice.rate_irr,
            rate_effective_date=invoice.rate_effective_date,
            rate_version=invoice.rate_version,
            rate_source=invoice.rate_source,
        )
    )
    session.flush()
    session.add_all(
        PurchaseInvoiceAllocation(
            company_id=invoice.company_id,
            invoice_id=invoice.id,
            invoice_line_id=uuid.UUID(line["invoice_line_id"]),
            receipt_line_id=uuid.UUID(match["receipt_line_id"]),
            quantity=Decimal(match["quantity"]),
            cleared_irr=Decimal(match["cleared_irr"]),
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
    access.require("purchasing", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    order, invoice = _invoice_source(session, access, order_id, invoice_id, write=True)
    documents.lock_order_documents(session, access.company_id, order.id)
    _require_active_invoice(session, invoice)
    record = journals.purchase_invoice_detail(session, access, invoice.id)
    if record is None:
        raise NotFoundError("invoice journal draft not found")
    if record.version != version or record.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return _posting_record(session, invoice.id, record)
    if order.is_service:
        return _post_service(session, access, order, invoice, record, approved_digest, version)

    if invoice.currency_code is not None and invoice.currency_code != "IRR":
        lock_invoices_book(session, access.company_id)
    evidence = _evidence(record)
    _require_unique_reference(session, order, invoice.id, evidence["reference_key"])
    source = _validated_source(session, access, order, invoice)
    lines = _planned_lines(session, order, invoice)
    line_evidence = [line.evidence() for line in lines]
    if evidence["source"] != source or evidence["lines"] != line_evidence:
        raise ConflictError("invoice review evidence changed", field_name="version")
    costs = _capitalized_vat_costs(
        session,
        access,
        invoice,
        line_evidence,
        evidence.get("vat", {}),
        approving=True,
    )
    if evidence.get("purchase_costs", []) != [cost.evidence() for cost in costs]:
        raise ConflictError("the reviewed purchase cost has changed", field_name="version")
    related = purchase_cost_reclassification.verify(
        session,
        access,
        "purchase_invoice",
        invoice.id,
        evidence,
        purchase_cost_reclassification.drafts(
            session, access, costs, invoice.branch_id, invoice.document_date
        ),
    )
    posted = journals.post(
        session,
        access,
        journal_id=record.id,
        version=version,
        approved_digest=approved_digest,
        purchase_invoice_id=invoice.id,
    )
    # Fiscal and chart locks are acquired by the ledger in that order. If an
    # account changed, roll back the journal and its number with the obligation.
    try:
        accounts = _account_mappings(session, access, lines)
    except InvalidInputError:
        raise ConflictError(
            "invoice posting account mapping changed", field_name="version"
        ) from None
    if evidence["account_mappings"] != accounts.evidence():
        raise ConflictError("invoice posting account mapping changed", field_name="version")
    invoice_vat.verify(
        session,
        access,
        invoice,
        "purchase",
        evidence.get("vat"),
        {line["invoice_line_id"]: int(line["net_irr"]) for line in line_evidence},
    )
    _record_payable(session, order, invoice, posted.id, evidence)
    purchases.create_units(
        session, access, order, posted, invoice, [(line.line, line.order_line) for line in lines],
        evidence.get("assets", {}), evidence.get("vat", {}),
    )
    purchase_cost_reclassification.post(session, access, invoice.id, related)
    if costs:
        receipt_costs.apply(
            session,
            access,
            PURCHASE_VAT_SOURCE,
            invoice.id,
            posted.journal,
            invoice.document_date,
            costs,
        )
    return _posting_record(session, invoice.id, posted)
