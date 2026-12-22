"""Recognize delivery revenue, relieve billed obligations and record FIFO cost."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from typing import Final, NotRequired, TypedDict, cast

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.ledger import StockPosition, StockSource, post_outbound
from didban.inventory.reservations import consume_for_order_line
from didban.inventory.sales_stock import (
    DISPATCH_SOURCE_KIND,
    SalesStockAllocation,
    SalesStockLineInput,
    plan_sales_dispatch,
)
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import (
    MAX_LINES,
    DraftInput,
    LineInput,
    Side,
    money,
    required_text,
)
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import get_accounts, require_branch
from didban.ledger.landed_cost_evidence import (
    LandedCostEvidence,
    landed_cost_evidence,
    posted_landed_cost_debits,
)
from didban.ledger.receipt_evidence import layer_inventory_debits
from didban.persistence.journal_models import JournalLine
from didban.persistence.models import ChartAccount, ChartAccountRole, Company
from didban.persistence.sales_dispatch_models import (
    SalesDispatchAllocation,
    SalesDispatchLine,
    SalesDispatchPosted,
)
from didban.persistence.sales_invoice_models import (
    SalesInvoiceAllocation,
    SalesInvoiceDeliveryAllocation,
)
from didban.persistence.stage2_models import CommercialPriceRule
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.trade import documents, orders, sales_credit
from didban.trade.delivery_fulfillment import InvoiceFulfillment, plan_invoice_fulfillment
from didban.trade.delivery_obligations import (
    dispatch_fulfillment_totals,
    require_supported_fiscal_start,
)

MAX_EVIDENCE: Final = 240
_MAX_DISPATCH_TOTAL_RIAL: Final = 10**26 - 1
_SALES_ROLES: Final[dict[str, Side]] = {
    "sales_discounts": "debit",
    "unbilled_sales": "debit",
    "sales_revenue": "credit",
    "cogs": "debit",
}
_POLICY: Final = {
    "decisions": ["D04", "D29"],
    "standards": [
        {
            "issuer": "Iranian Audit Organization",
            "standard": "8",
            "sections": [29, 46],
            "source": "https://hesabgaranpishtaz.ir/wp-content/uploads/2023/12/8.pdf",
        },
        {
            "issuer": "Iranian Audit Organization",
            "standard": "43",
            "sections": ["9", "31-38", "105-109", "131"],
            "applicable_fiscal_years_from_jalali": "1404-01-01",
            "source": "https://github.com/seiahposh/accounting-iran-standards/blob/master/"
            "standards/43-revenue-from-contracts/source/standard.md",
        },
    ],
}


@dataclass(frozen=True)
class PreparationInput:
    version: int | None
    control_confirmed: bool
    control_evidence: str
    contract_confirmed: bool
    contract_evidence: str
    no_vat_confirmed: bool
    vat_basis: str
    margin_exception_reason: str | None = None


class _LayerEvidence(TypedDict):
    receipt_line_id: str
    receipt_journal_id: str
    receipt_journal_version: int
    debit_position: int
    received_on: str
    quantity: str
    cost_irr: str
    moved_layer_id: NotRequired[str]
    landed_cost: NotRequired[LandedCostEvidence]


class _InvoiceMatchEvidence(TypedDict):
    invoice_id: str
    invoice_line_id: str
    quantity: str
    relieved_irr: str
    discount_irr: NotRequired[str]
    invoice_journal_id: str
    invoice_journal_version: int
    credit_positions: list[int]


class _LineEvidence(TypedDict):
    dispatch_line_id: str
    order_line_id: str
    item_id: str
    item_name: str
    unit: str
    quantity: str
    revenue_irr: str
    cost_irr: str
    layers: list[_LayerEvidence]
    invoice_matches: NotRequired[list[_InvoiceMatchEvidence]]
    lot_id: NotRequired[str]


class MarginLine(TypedDict):
    dispatch_line_id: str
    rule_id: str
    rule_version: int
    margin_irr: str
    unit_margin_floor_irr: str
    below_floor: bool


class MarginReview(TypedDict):
    lines: list[MarginLine]
    exception_reason: str | None


class _Operation(TypedDict):
    source: dict[str, str | None]
    account_mappings: dict[str, object]
    control_evidence: str
    contract_evidence: str
    vat_basis: str
    revenue_irr: str
    cost_irr: str
    billed_irr: NotRequired[str]
    lines: list[_LineEvidence]
    margin_review: NotRequired[MarginReview]


@dataclass(frozen=True)
class EntryRecord:
    account_code: str
    account_title: str
    side: str
    amount_irr: str


@dataclass(frozen=True)
class PostingRecord:
    dispatch_id: uuid.UUID
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    status: documents.DocumentStatus
    customer_name: str
    control_evidence: str
    contract_evidence: str
    vat_basis: str
    revenue_irr: str
    cost_irr: str
    billed_irr: str
    unbilled_irr: str | None
    posted_at: datetime | None
    lines: list[_LineEvidence]
    entries: tuple[EntryRecord, ...]
    margin_review: MarginReview | None = None
    number: str | None = None


@dataclass(frozen=True)
class _PlannedLayer:
    allocation: SalesStockAllocation
    inventory_debit: JournalLine
    landed_cost_debit: JournalLine | None

    def evidence(self) -> _LayerEvidence:
        evidence: _LayerEvidence = {
            "receipt_line_id": str(self.allocation.receipt_line_id),
            "receipt_journal_id": str(self.inventory_debit.journal_id),
            "receipt_journal_version": self.inventory_debit.version,
            "debit_position": self.inventory_debit.position,
            "received_on": self.allocation.receipt_document_date.isoformat(),
            "quantity": money(self.allocation.quantity),
            "cost_irr": money(self.allocation.value_irr),
        }
        if self.allocation.moved:
            evidence["moved_layer_id"] = str(self.allocation.layer_id)
        if self.allocation.landed_cost is not None and self.landed_cost_debit is not None:
            evidence["landed_cost"] = landed_cost_evidence(
                self.allocation.landed_cost, self.landed_cost_debit
            )
        return evidence


@dataclass(frozen=True)
class _PlannedLine:
    line: TradeDocumentLine
    order_line: TradeOrderLine
    revenue_irr: int
    layers: tuple[_PlannedLayer, ...]
    invoice_matches: tuple[InvoiceFulfillment, ...]

    @property
    def cost_irr(self) -> int:
        return sum(int(layer.allocation.value_irr) for layer in self.layers)

    @property
    def billed_irr(self) -> int:
        return sum(match.relieved_irr + match.discount_irr for match in self.invoice_matches)

    @property
    def discount_irr(self) -> int:
        return sum(match.discount_irr for match in self.invoice_matches)

    def evidence(self) -> _LineEvidence:
        evidence: _LineEvidence = {
            "dispatch_line_id": str(self.line.id),
            "order_line_id": str(self.order_line.id),
            "item_id": str(self.order_line.item_id),
            "item_name": self.order_line.item_name,
            "unit": self.order_line.unit,
            "quantity": money(self.line.quantity),
            "revenue_irr": str(self.revenue_irr),
            "cost_irr": str(self.cost_irr),
            "layers": [layer.evidence() for layer in self.layers],
            "invoice_matches": [
                {
                    "invoice_id": str(match.invoice_id),
                    "invoice_line_id": str(match.invoice_line_id),
                    "quantity": money(match.quantity),
                    "relieved_irr": str(match.relieved_irr),
                    **({"discount_irr": str(match.discount_irr)} if match.discount_irr else {}),
                    "invoice_journal_id": str(match.journal_id),
                    "invoice_journal_version": match.journal_version,
                    "credit_positions": list(match.credit_positions),
                }
                for match in self.invoice_matches
            ],
        }
        if self.line.lot_id is not None:
            evidence["lot_id"] = str(self.line.lot_id)
        return evidence


@dataclass(frozen=True)
class _AccountSet:
    mappings: dict[str, tuple[ChartAccount, int]]
    historical: dict[uuid.UUID, ChartAccount]
    obligations: dict[uuid.UUID, ChartAccount]

    def evidence(self) -> dict[str, object]:
        evidence = {
            "sales": {
                role: {
                    "account_id": str(account.id),
                    "account_version": account.version,
                    "role_version": version,
                }
                for role, (account, version) in self.mappings.items()
            },
            "historical_inventory": {
                str(account_id): account.version for account_id, account in self.historical.items()
            },
        }
        if self.obligations:
            evidence["historical_delivery_obligations"] = {
                str(account_id): account.version for account_id, account in self.obligations.items()
            }
        return evidence


def _dispatch_source(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    dispatch_id: uuid.UUID,
    *,
    write: bool = False,
) -> tuple[TradeOrder, TradeDocument]:
    access.require("journals", "view")
    query = select(Company.profile).where(
        Company.id == access.company_id, Company.status == "active"
    )
    if session.scalar(query.with_for_update(read=True) if write else query) != "commercial":
        raise NotFoundError("commercial sales dispatch not found")
    return documents.get_document(
        session,
        access,
        kind="sale",
        order_id=order_id,
        document_type="movement",
        document_id=dispatch_id,
    )


def _validated_source(
    session: Session, access: CompanyAccess, order: TradeOrder, dispatch: TradeDocument
) -> dict[str, str | None]:
    fiscal_start = require_supported_fiscal_start(
        session, access.company_id, dispatch.document_date
    )
    warehouse = documents.get_active_warehouse(session, access, dispatch.warehouse_id)
    effective_branch = warehouse.branch_id if warehouse.branch_id is not None else order.branch_id
    if effective_branch != dispatch.branch_id:
        raise ConflictError("dispatch warehouse branch changed", field_name="version")
    require_branch(session, access, order.branch_id, lock=True)
    if dispatch.branch_id != order.branch_id:
        require_branch(session, access, dispatch.branch_id, lock=True)
    master_data.require_reference(
        session,
        access,
        record_id=order.counterparty_id,
        kind="counterparty",
        field_name="customer_id",
        branch_id=dispatch.branch_id,
    )
    return {
        "dispatch_id": str(dispatch.id),
        "order_id": str(order.id),
        **orders.contract_evidence(order),
        "customer_id": str(order.counterparty_id),
        "customer_name": order.counterparty_name,
        "document_date": dispatch.document_date.isoformat(),
        "fiscal_start": fiscal_start.isoformat(),
        "warehouse_id": str(dispatch.warehouse_id),
        "warehouse_branch_id": str(warehouse.branch_id)
        if warehouse.branch_id is not None
        else None,
        "branch_id": str(dispatch.branch_id) if dispatch.branch_id is not None else None,
    }


def _planned_lines(
    session: Session, order: TradeOrder, dispatch: TradeDocument
) -> tuple[_PlannedLine, ...]:
    source_lines = documents.document_lines(session, dispatch)
    allocations = plan_sales_dispatch(
        session,
        company_id=dispatch.company_id,
        warehouse_id=dispatch.warehouse_id,
        branch_id=dispatch.branch_id,
        document_date=dispatch.document_date,
        lines=tuple(
            SalesStockLineInput(
                line.id, order_line.id, order_line.item_id, line.quantity, order_line.quantity,
                line.lot_id,
            )
            for line, order_line in source_lines
        ),
    )
    fulfilled = plan_invoice_fulfillment(session, order, dispatch, source_lines)
    historical_debits = layer_inventory_debits(
        session,
        dispatch.company_id,
        {allocation.layer_id: allocation.receipt_line_id for allocation in allocations},
    )
    landed_debits = posted_landed_cost_debits(
        session, dispatch.company_id,
        {allocation.landed_cost.adjustment_id for allocation in allocations
         if allocation.landed_cost is not None},
    )
    by_line = defaultdict(list)
    for allocation in allocations:
        by_line[allocation.dispatch_line_id].append(allocation)
    output = []
    for index, (line, order_line) in enumerate(source_lines):
        revenue = Fraction(line.quantity) * Fraction(order_line.unit_price_irr)
        if revenue.denominator != 1 or revenue <= 0:
            raise InvalidInputError(
                "delivery revenue must be a positive whole-rial amount",
                field_name=f"lines.{index}.quantity",
            )
        layers = []
        for allocation in by_line[line.id]:
            debit = historical_debits.get(allocation.layer_id)
            if debit is None:
                raise InvalidInputError(
                    "receipt inventory debit evidence is unavailable",
                    field_name=f"lines.{index}.quantity",
                )
            landed_debit = None
            if allocation.landed_cost is not None:
                landed_debit = landed_debits.get(allocation.landed_cost.adjustment_id)
                if (
                    landed_debit is None
                    or landed_debit.journal_id != allocation.landed_cost.journal_id
                ):
                    raise InvalidInputError(
                        "posted landed cost debit evidence is unavailable",
                        field_name=f"lines.{index}.quantity",
                    )
            layers.append(_PlannedLayer(allocation, debit, landed_debit))
        planned = _PlannedLine(
            line, order_line, revenue.numerator, tuple(layers), fulfilled[line.id]
        )
        if not planned.layers or planned.cost_irr <= 0:
            raise InvalidInputError(
                "delivery cost is unavailable", field_name=f"lines.{index}.quantity"
            )
        output.append(planned)
    return tuple(output)


def _margin_review(
    session: Session, company_id: uuid.UUID, lines: tuple[_PlannedLine, ...],
    reason: str | None,
) -> MarginReview | None:
    checked: list[MarginLine] = []
    for line in lines:
        if line.order_line.price_rule_id is None:
            continue
        rule = session.get(CommercialPriceRule, line.order_line.price_rule_id)
        if rule is None or rule.company_id != company_id:
            raise ConflictError("the reviewed price rule is unavailable")
        if rule.margin_floor_irr is None:
            continue
        margin = line.revenue_irr - line.discount_irr - line.cost_irr
        floor = Fraction(rule.margin_floor_irr) * Fraction(line.line.quantity)
        checked.append({
            "dispatch_line_id": str(line.line.id), "rule_id": str(rule.id),
            "rule_version": rule.version, "margin_irr": str(margin),
            "unit_margin_floor_irr": money(rule.margin_floor_irr), "below_floor": margin < floor,
        })
    below_floor = any(item["below_floor"] for item in checked)
    if below_floor and reason is None:
        raise InvalidInputError(
            "provide evidence for approval of the below-floor margin",
            field_name="margin_exception_reason",
        )
    if not below_floor and reason is not None:
        raise InvalidInputError(
            "the margin does not require an exception", field_name="margin_exception_reason",
        )
    return {
        "lines": checked,
        "exception_reason": required_text(reason, "margin_exception_reason", maximum=MAX_EVIDENCE)
        if reason is not None else None,
    } if checked else None


def _account_mappings(
    session: Session, access: CompanyAccess, lines: Sequence[_PlannedLine]
) -> _AccountSet:
    chart.lock_chart(session, access.company_id, for_posting=True)
    roles_needed = set(_SALES_ROLES)
    if not any(line.revenue_irr > line.billed_irr for line in lines):
        roles_needed.remove("unbilled_sales")
    if not any(line.discount_irr for line in lines):
        roles_needed.remove("sales_discounts")
    roles = tuple(
        session.scalars(
            select(ChartAccountRole)
            .where(
                ChartAccountRole.company_id == access.company_id,
                ChartAccountRole.role.in_(roles_needed),
            )
            .order_by(ChartAccountRole.role)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    )
    sales_ids = {mapping.account_id for mapping in roles}
    historical_ids = {
        debit.account_id
        for line in lines
        for layer in line.layers
        for debit in (layer.inventory_debit, layer.landed_cost_debit)
        if debit is not None
    }
    obligation_ids = {match.credit.account_id for line in lines for match in line.invoice_matches}
    accounts = get_accounts(session, access, sales_ids | historical_ids | obligation_ids)
    if len(sales_ids) != len(roles_needed) or (historical_ids | obligation_ids) & sales_ids:
        raise InvalidInputError(
            "configure separate sales posting accounts", field_name="account_mapping"
        )
    mappings = {}
    for mapping in roles:
        account = accounts.get(mapping.account_id)
        if account is None or not _valid_operating_account(account, _SALES_ROLES[mapping.role]):
            raise InvalidInputError(
                "sales posting roles require active subsidiary accounts",
                field_name="account_mapping",
            )
        details = (account.detail1_type, account.detail2_type)
        if (
            (account.detail1_required and account.detail1_type != "counterparty")
            or (account.detail2_required and account.detail2_type != "counterparty")
            or (mapping.role == "unbilled_sales" and "counterparty" not in details)
            or (mapping.role == "sales_discounts" and not account.code.startswith("6"))
        ):
            raise InvalidInputError(
                "configure supported customer detail on sales posting accounts",
                field_name="account_mapping",
            )
        mappings[mapping.role] = (account, mapping.version)
    historical = {
        identity: accounts[identity] for identity in historical_ids if identity in accounts
    }
    if historical.keys() != historical_ids or not all(
        _valid_operating_account(account, "debit") for account in historical.values()
    ):
        raise InvalidInputError(
            "historical inventory account is unavailable", field_name="account_mapping"
        )
    obligations = {
        identity: accounts[identity] for identity in obligation_ids if identity in accounts
    }
    if obligations.keys() != obligation_ids or not all(
        _valid_operating_account(account, "credit") for account in obligations.values()
    ):
        raise InvalidInputError(
            "historical delivery obligation account is unavailable", field_name="account_mapping"
        )
    return _AccountSet(mappings, historical, obligations)


def _valid_operating_account(account: ChartAccount, normal_balance: Side) -> bool:
    return (
        account.is_active
        and account.level == "subsidiary"
        and account.normal_balance == normal_balance
        and not account.code.startswith("9")
    )


def _journal_lines(
    order: TradeOrder, lines: Sequence[_PlannedLine], accounts: _AccountSet
) -> tuple[LineInput, ...]:
    revenue = sum(line.revenue_irr for line in lines)
    cost = sum(line.cost_irr for line in lines)
    billed = sum(line.billed_irr for line in lines)
    if max(revenue, cost) > _MAX_DISPATCH_TOTAL_RIAL:
        raise InvalidInputError("dispatch exceeds the posting amount limit", field_name="lines")
    amounts = {
        "unbilled_sales": revenue - billed, "sales_revenue": revenue, "cogs": cost,
        "sales_discounts": sum(line.discount_irr for line in lines),
    }
    result = []
    for role, side in _SALES_ROLES.items():
        if not amounts[role]:
            continue
        account, _ = accounts.mappings[role]
        key = LedgerLeg(
            account.id,
            order.counterparty_id if account.detail1_type == "counterparty" else None,
            order.counterparty_id if account.detail2_type == "counterparty" else None,
        )
        result.extend(key.whole_rial_lines(amounts[role], side))
    historical: dict[LedgerLeg, int] = defaultdict(int)
    obligations: dict[LedgerLeg, int] = defaultdict(int)
    for line in lines:
        for match in line.invoice_matches:
            obligations[match.credit] += match.relieved_irr
        for layer in line.layers:
            key = LedgerLeg.from_line(layer.inventory_debit)
            amount = int(layer.allocation.value_irr)
            if layer.allocation.landed_cost is not None and layer.landed_cost_debit is not None:
                landed = int(layer.allocation.landed_cost.value_irr)
                historical[LedgerLeg.from_line(layer.landed_cost_debit)] += landed
                amount -= landed
            historical[key] += amount
    for key, amount in obligations.items():
        result.extend(key.whole_rial_lines(amount, "debit"))
    for key, amount in historical.items():
        result.extend(key.whole_rial_lines(amount, "credit"))
    if len(result) > MAX_LINES:
        raise InvalidInputError("dispatch requires too many journal lines", field_name="lines")
    return tuple(result)


def _evidence(record: journals.JournalRecord) -> _Operation:
    if not record.revision.operation:
        raise ConflictError("dispatch journal lacks review evidence", field_name="version")
    return cast(_Operation, record.revision.operation)


def _unbilled_amount(session: Session, delivery: SalesDispatchPosted) -> str:
    cleared = session.scalar(
        select(func.sum(SalesInvoiceAllocation.cleared_irr))
        .join(
            SalesDispatchLine,
            and_(
                SalesDispatchLine.company_id == SalesInvoiceAllocation.company_id,
                SalesDispatchLine.dispatch_line_id == SalesInvoiceAllocation.dispatch_line_id,
            ),
        )
        .where(
            SalesDispatchLine.company_id == delivery.company_id,
            SalesDispatchLine.dispatch_id == delivery.dispatch_id,
        )
    )
    relieved = sum(
        int(amount)
        for _, _, _, amount in dispatch_fulfillment_totals(
            session, delivery.company_id, {delivery.dispatch_id}
        )
    )
    return str(int(delivery.revenue_irr) - int(cleared or 0) - relieved)


def _posting_record(
    session: Session, dispatch_id: uuid.UUID, record: journals.JournalRecord
) -> PostingRecord:
    evidence = _evidence(record)
    posted = record.journal.posted_at is not None
    delivery = (
        session.get(SalesDispatchPosted, (record.journal.company_id, dispatch_id))
        if posted
        else None
    )
    if posted and delivery is None:
        raise RuntimeError("posted dispatch is missing its stock movement and unbilled asset")
    return PostingRecord(
        dispatch_id=dispatch_id,
        journal_id=record.id,
        journal_number=record.journal.number,
        number=(record.journal.approval or {}).get("source_number"),
        version=record.version,
        digest=record.digest,
        status="posted" if posted else "draft",
        customer_name=evidence["source"]["customer_name"] or "",
        control_evidence=evidence["control_evidence"],
        contract_evidence=evidence["contract_evidence"],
        vat_basis=evidence["vat_basis"],
        revenue_irr=evidence["revenue_irr"],
        cost_irr=evidence["cost_irr"],
        billed_irr=evidence.get("billed_irr", "0"),
        unbilled_irr=_unbilled_amount(session, delivery) if delivery is not None else None,
        posted_at=record.journal.posted_at,
        lines=evidence["lines"],
        entries=tuple(
            EntryRecord(line.account_code, line.account_title, line.side, money(line.amount_irr))
            for line in record.lines
        ),
        margin_review=evidence.get("margin_review"),
    )


def get_posting(
    session: Session, access: CompanyAccess, *, order_id: uuid.UUID, dispatch_id: uuid.UUID
) -> PostingRecord | None:
    _dispatch_source(session, access, order_id, dispatch_id)
    record = journals.sales_dispatch_detail(session, access, dispatch_id)
    return _posting_record(session, dispatch_id, record) if record is not None else None


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    dispatch_id: uuid.UUID,
    review: PreparationInput,
) -> PostingRecord:
    access = orders.lock_current_membership(session, access)
    access.require("inventory", "create")
    access.require("sales", "create")
    access.require("journals", "create")
    order, dispatch = _dispatch_source(session, access, order_id, dispatch_id, write=True)
    documents.lock_order_documents(session, access.company_id, order.id)
    current = journals.sales_dispatch_detail(session, access, dispatch.id)
    if current is not None and current.journal.posted_at is not None:
        raise ConflictError("sales dispatch is already posted", field_name="version")
    for field in ("control_confirmed", "contract_confirmed", "no_vat_confirmed"):
        if getattr(review, field) is not True:
            raise InvalidInputError("explicit confirmation is required", field_name=field)
    control = required_text(review.control_evidence, "control_evidence", maximum=MAX_EVIDENCE)
    contract = required_text(review.contract_evidence, "contract_evidence", maximum=MAX_EVIDENCE)
    vat = required_text(review.vat_basis, "vat_basis", maximum=MAX_EVIDENCE)
    source = _validated_source(session, access, order, dispatch)
    lines = _planned_lines(session, order, dispatch)
    margin = _margin_review(session, access.company_id, lines, review.margin_exception_reason)
    accounts = _account_mappings(session, access, lines)
    record = journals.prepare_sales_dispatch(
        session,
        access,
        dispatch_id=dispatch.id,
        expected_version=review.version,
        draft=DraftInput(
            dispatch.document_date,
            dispatch.branch_id,
            f"تحویل فروش {dispatch.id}",
            _journal_lines(order, lines, accounts),
        ),
        operation={
            "policy": _POLICY,
            "source": source,
            "control_confirmed": True,
            "control_evidence": control,
            "contract_confirmed": True,
            "contract_evidence": contract,
            "no_vat_confirmed": True,
            "vat_basis": vat,
            "account_mappings": accounts.evidence(),
            "revenue_irr": str(sum(line.revenue_irr for line in lines)),
            "cost_irr": str(sum(line.cost_irr for line in lines)),
            "billed_irr": str(sum(line.billed_irr for line in lines)),
            "lines": [line.evidence() for line in lines],
            **({"margin_review": margin} if margin else {}),
        },
    )
    return _posting_record(session, dispatch.id, record)


def _record_dispatch(
    session: Session,
    order: TradeOrder,
    dispatch: TradeDocument,
    journal_id: uuid.UUID,
    evidence: _Operation,
) -> None:
    session.add(
        SalesDispatchPosted(
            company_id=dispatch.company_id,
            dispatch_id=dispatch.id,
            order_id=order.id,
            customer_id=order.counterparty_id,
            warehouse_id=dispatch.warehouse_id,
            branch_id=dispatch.branch_id,
            document_date=dispatch.document_date,
            journal_id=journal_id,
            revenue_irr=Decimal(evidence["revenue_irr"]),
            cost_irr=Decimal(evidence["cost_irr"]),
        )
    )
    session.flush()
    session.add_all(
        SalesDispatchLine(
            company_id=dispatch.company_id,
            dispatch_line_id=uuid.UUID(line["dispatch_line_id"]),
            dispatch_id=dispatch.id,
            order_id=order.id,
            order_line_id=uuid.UUID(line["order_line_id"]),
            item_id=uuid.UUID(line["item_id"]),
            quantity=Decimal(line["quantity"]),
            revenue_irr=Decimal(line["revenue_irr"]),
            cost_irr=Decimal(line["cost_irr"]),
        )
        for line in evidence["lines"]
    )
    session.flush()
    for line in evidence["lines"]:
        totals: dict[str, tuple[Decimal, Decimal]] = {}
        for layer in line["layers"]:
            receipt = layer["receipt_line_id"]
            quantity, value = totals.get(receipt, (Decimal(0), Decimal(0)))
            totals[receipt] = (
                quantity + Decimal(layer["quantity"]), value + Decimal(layer["cost_irr"])
            )
        session.add_all(
            SalesDispatchAllocation(
                company_id=dispatch.company_id,
                dispatch_line_id=uuid.UUID(line["dispatch_line_id"]),
                receipt_line_id=uuid.UUID(receipt),
                quantity=quantity,
                cost_irr=value,
            )
            for receipt, (quantity, value) in totals.items()
        )
    session.add_all(
        SalesInvoiceDeliveryAllocation(
            company_id=dispatch.company_id,
            dispatch_line_id=uuid.UUID(line["dispatch_line_id"]),
            invoice_line_id=uuid.UUID(match["invoice_line_id"]),
            quantity=Decimal(match["quantity"]),
            relieved_irr=Decimal(match["relieved_irr"]),
            discount_irr=Decimal(match.get("discount_irr", "0")),
        )
        for line in evidence["lines"]
        for match in line.get("invoice_matches", [])
    )
    session.flush()


def post(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    dispatch_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> PostingRecord:
    access = orders.lock_current_membership(session, access)
    access.require("inventory", "approve")
    access.require("sales", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    order, dispatch = _dispatch_source(session, access, order_id, dispatch_id, write=True)
    documents.lock_order_documents(session, access.company_id, order.id)
    record = journals.sales_dispatch_detail(session, access, dispatch.id)
    if record is None:
        raise NotFoundError("dispatch journal draft not found")
    if record.version != version or record.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return _posting_record(session, dispatch.id, record)
    credit = sales_credit.posting_basis(session, access, order, dispatch.document_date)
    evidence = _evidence(record)
    source = _validated_source(session, access, order, dispatch)
    lines = _planned_lines(session, order, dispatch)
    approved_lines = [
        {**line, "invoice_matches": line.get("invoice_matches", [])} for line in evidence["lines"]
    ]
    if evidence["source"] != source or approved_lines != [line.evidence() for line in lines]:
        raise ConflictError("dispatch stock or review evidence changed", field_name="version")
    margin = evidence.get("margin_review")
    current_margin = _margin_review(
        session, access.company_id, lines, margin["exception_reason"] if margin else None,
    )
    if current_margin != margin:
        raise ConflictError("dispatch margin review changed", field_name="version")
    posted = journals.post(
        session,
        access,
        journal_id=record.id,
        version=version,
        approved_digest=approved_digest,
        sales_dispatch_id=dispatch.id,
    )
    # The ledger locks the fiscal period before the chart. The mapping recheck
    # uses that chart lock and a mismatch rolls back the journal and number.
    try:
        accounts = _account_mappings(session, access, lines)
    except InvalidInputError:
        raise ConflictError(
            "dispatch posting account mapping changed", field_name="version"
        ) from None
    if evidence["account_mappings"] != accounts.evidence():
        raise ConflictError("dispatch posting account mapping changed", field_name="version")
    _post_stock_issues(session, access, dispatch, posted.id, lines)
    _record_dispatch(session, order, dispatch, posted.id, evidence)
    sales_credit.verify_posted(session, access, order, dispatch.document_date, credit)
    return _posting_record(session, dispatch.id, posted)


def _post_stock_issues(
    session: Session,
    access: CompanyAccess,
    dispatch: TradeDocument,
    journal_id: uuid.UUID,
    lines: Sequence[_PlannedLine],
) -> None:
    """Post each line to the inventory ledger and require the approved FIFO consumption."""
    for line in lines:
        position = StockPosition(
            line.order_line.item_id, dispatch.warehouse_id, dispatch.branch_id, line.line.lot_id
        )
        quantity = line.line.quantity
        issued = post_outbound(
            session,
            company_id=access.company_id,
            kind="sales_issue",
            position=position,
            source=StockSource(
                kind=DISPATCH_SOURCE_KIND,
                document_id=dispatch.id,
                line_id=line.line.id,
                document_date=dispatch.document_date,
                journal_id=journal_id,
                posted_by=access.actor.user_id,
            ),
            quantity=quantity,
        )
        consume_for_order_line(
            session,
            company_id=access.company_id,
            order_line_id=line.order_line.id,
            position=position,
            quantity=quantity,
        )
        consumed = [
            (
                entry.layer_id, entry.source_line_id, entry.quantity, entry.value_irr,
                entry.landed_cost,
            )
            for entry in issued.consumptions
        ]
        approved = [
            (
                layer.allocation.layer_id,
                layer.allocation.receipt_line_id,
                layer.allocation.quantity,
                layer.allocation.value_irr,
                layer.allocation.landed_cost,
            )
            for layer in line.layers
        ]
        if consumed != approved or issued.value_irr != line.cost_irr:
            raise ConflictError("dispatch stock or review evidence changed", field_name="version")
