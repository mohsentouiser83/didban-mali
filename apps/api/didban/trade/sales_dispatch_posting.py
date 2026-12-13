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

from sqlalchemy import and_, func, select, tuple_
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.sales_stock import (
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
from didban.ledger.receipt_evidence import posted_receipt_entry
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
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
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.trade import documents, orders
from didban.trade.delivery_fulfillment import InvoiceFulfillment, plan_invoice_fulfillment
from didban.trade.delivery_obligations import (
    dispatch_fulfillment_totals,
    require_supported_fiscal_start,
)

MAX_EVIDENCE: Final = 240
_MAX_DISPATCH_TOTAL_RIAL: Final = 10**26 - 1
_SALES_ROLES: Final[dict[str, Side]] = {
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


class _LayerEvidence(TypedDict):
    receipt_line_id: str
    receipt_journal_id: str
    receipt_journal_version: int
    debit_position: int
    received_on: str
    quantity: str
    cost_irr: str


class _InvoiceMatchEvidence(TypedDict):
    invoice_id: str
    invoice_line_id: str
    quantity: str
    relieved_irr: str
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


@dataclass(frozen=True)
class _PlannedLayer:
    allocation: SalesStockAllocation
    inventory_debit: JournalLine

    def evidence(self) -> _LayerEvidence:
        return {
            "receipt_line_id": str(self.allocation.receipt_line_id),
            "receipt_journal_id": str(self.inventory_debit.journal_id),
            "receipt_journal_version": self.inventory_debit.version,
            "debit_position": self.inventory_debit.position,
            "received_on": self.allocation.receipt_document_date.isoformat(),
            "quantity": money(self.allocation.quantity),
            "cost_irr": money(self.allocation.value_irr),
        }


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
        return sum(match.relieved_irr for match in self.invoice_matches)

    def evidence(self) -> _LineEvidence:
        return {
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
                    "invoice_journal_id": str(match.journal_id),
                    "invoice_journal_version": match.journal_version,
                    "credit_positions": list(match.credit_positions),
                }
                for match in self.invoice_matches
            ],
        }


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


def _receipt_inventory_debits(
    session: Session, dispatch: TradeDocument, allocations: Sequence[SalesStockAllocation]
) -> dict[uuid.UUID, JournalLine]:
    query = (
        select(PurchaseReceiptLayer, JournalVersion)
        .join(
            Journal,
            and_(
                Journal.company_id == PurchaseReceiptLayer.company_id,
                Journal.id == PurchaseReceiptLayer.journal_id,
                Journal.purchase_receipt_id == PurchaseReceiptLayer.receipt_id,
                Journal.posted_at.is_not(None),
            ),
        )
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == Journal.company_id,
                JournalVersion.journal_id == Journal.id,
                JournalVersion.version == Journal.current_version,
            ),
        )
        .where(
            PurchaseReceiptLayer.company_id == dispatch.company_id,
            PurchaseReceiptLayer.warehouse_id == dispatch.warehouse_id,
            PurchaseReceiptLayer.branch_id == dispatch.branch_id,
            PurchaseReceiptLayer.receipt_line_id.in_(
                {allocation.receipt_line_id for allocation in allocations}
            ),
        )
    )
    sources = session.execute(query).all()
    versions = {(revision.journal_id, revision.version) for _, revision in sources}
    debits = {
        (line.journal_id, line.version, line.position): line
        for line in session.scalars(
            select(JournalLine).where(
                JournalLine.company_id == dispatch.company_id,
                tuple_(JournalLine.journal_id, JournalLine.version).in_(versions),
                JournalLine.side == "debit",
                JournalLine.is_replacement.is_(False),
            )
        )
    }
    recorded = {}
    for layer, revision in sources:
        debit = posted_receipt_entry(layer, revision, debits, "debit")
        if debit is not None:
            recorded[layer.receipt_line_id] = debit
    return recorded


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
                line.id, order_line.id, order_line.item_id, line.quantity, order_line.quantity
            )
            for line, order_line in source_lines
        ),
    )
    fulfilled = plan_invoice_fulfillment(session, order, dispatch, source_lines)
    historical_debits = _receipt_inventory_debits(session, dispatch, allocations)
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
            debit = historical_debits.get(allocation.receipt_line_id)
            if debit is None or debit.journal_id != allocation.receipt_journal_id:
                raise InvalidInputError(
                    "receipt inventory debit evidence is unavailable",
                    field_name=f"lines.{index}.quantity",
                )
            layers.append(_PlannedLayer(allocation, debit))
        planned = _PlannedLine(
            line, order_line, revenue.numerator, tuple(layers), fulfilled[line.id]
        )
        if not planned.layers or planned.cost_irr <= 0:
            raise InvalidInputError(
                "delivery cost is unavailable", field_name=f"lines.{index}.quantity"
            )
        output.append(planned)
    return tuple(output)


def _account_mappings(
    session: Session, access: CompanyAccess, lines: Sequence[_PlannedLine]
) -> _AccountSet:
    chart.lock_chart(session, access.company_id, for_posting=True)
    roles_needed = set(_SALES_ROLES)
    if not any(line.revenue_irr > line.billed_irr for line in lines):
        roles_needed.remove("unbilled_sales")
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
    historical_ids = {layer.inventory_debit.account_id for line in lines for layer in line.layers}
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
    amounts = {"unbilled_sales": revenue - billed, "sales_revenue": revenue, "cogs": cost}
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
            historical[key] += int(layer.allocation.value_irr)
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
    session.add_all(
        SalesDispatchAllocation(
            company_id=dispatch.company_id,
            dispatch_line_id=uuid.UUID(line["dispatch_line_id"]),
            receipt_line_id=uuid.UUID(layer["receipt_line_id"]),
            quantity=Decimal(layer["quantity"]),
            cost_irr=Decimal(layer["cost_irr"]),
        )
        for line in evidence["lines"]
        for layer in line["layers"]
    )
    session.add_all(
        SalesInvoiceDeliveryAllocation(
            company_id=dispatch.company_id,
            dispatch_line_id=uuid.UUID(line["dispatch_line_id"]),
            invoice_line_id=uuid.UUID(match["invoice_line_id"]),
            quantity=Decimal(match["quantity"]),
            relieved_irr=Decimal(match["relieved_irr"]),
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
    evidence = _evidence(record)
    source = _validated_source(session, access, order, dispatch)
    lines = _planned_lines(session, order, dispatch)
    approved_lines = [
        {**line, "invoice_matches": line.get("invoice_matches", [])} for line in evidence["lines"]
    ]
    if evidence["source"] != source or approved_lines != [line.evidence() for line in lines]:
        raise ConflictError("dispatch stock or review evidence changed", field_name="version")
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
    _record_dispatch(session, order, dispatch, posted.id, evidence)
    return _posting_record(session, dispatch.id, posted)
