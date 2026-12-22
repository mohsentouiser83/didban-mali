"""Prepare and post an approved purchase receipt before its supplier invoice."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Final, NotRequired, TypedDict, cast

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.budgets import purchases
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.ledger import (
    StockPosition,
    StockSource,
    lock_stock_items,
    post_inbound,
    reject_later_issue,
)
from didban.inventory.purchase_receipts import (
    ReceiptLayerInput,
    record_purchase_receipt_layers,
    validate_purchase_receipt_capacity,
)
from didban.inventory.sales_stock import RECEIPT_SOURCE_KIND
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, Side, money, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.models import ChartAccount, ChartAccountRole, Company
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.persistence.trade_models import TradeOrder, TradeOrderLine
from didban.trade import documents, orders

VALUE_PATTERN: Final = r"^[0-9]{1,24}$"
MAX_EVIDENCE_LENGTH: Final = 240
_WHOLE_RIAL = re.compile(VALUE_PATTERN)
_ROLE_SIDES: Final[dict[str, Side]] = {
    "inventory": "debit",
    "goods_received_not_invoiced": "credit",
}
_POLICY: Final = {
    "decision": "D03",
    "issuer": "Iranian Audit Organization",
    "standard": "8",
    "sections": [6, 7, 29, 53],
    "effective_from_jalali": "1380-01-01",
    "source": "https://hesabgaranpishtaz.ir/wp-content/uploads/2023/12/8.pdf",
}


@dataclass(frozen=True)
class LineInputValue:
    receipt_line_id: uuid.UUID
    value_irr: str


@dataclass(frozen=True)
class PreparationInput:
    version: int | None
    control_confirmed: bool
    control_evidence: str
    cost_evidence: str
    lines: tuple[LineInputValue, ...]
    in_transit: bool = False


@dataclass(frozen=True)
class EntryRecord:
    account_code: str
    account_title: str
    side: str
    amount_irr: str


class _LineEvidence(TypedDict):
    receipt_line_id: str
    order_line_id: str
    item_id: str
    item_name: str
    unit: str
    quantity: str
    ordered_quantity: str
    value_irr: str
    lot_id: NotRequired[str]


class _Operation(TypedDict):
    source: dict[str, str | None]
    account_mappings: dict[str, dict[str, int | str]]
    control_evidence: str
    cost_evidence: str
    lines: list[_LineEvidence]
    in_transit: NotRequired[bool]


@dataclass(frozen=True)
class PostingRecord:
    receipt_id: uuid.UUID
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    status: documents.DocumentStatus
    control_evidence: str
    cost_evidence: str
    total_irr: str
    lines: list[_LineEvidence]
    entries: tuple[EntryRecord, ...]
    posted_at: datetime | None
    in_transit: bool = False
    number: str | None = None


@dataclass(frozen=True)
class _AccountMapping:
    account: ChartAccount
    version: int


@dataclass(frozen=True)
class _ValuedLine:
    layer: ReceiptLayerInput
    item_name: str
    unit: str

    def evidence(self) -> _LineEvidence:
        evidence: _LineEvidence = {
            "receipt_line_id": str(self.layer.receipt_line_id),
            "order_line_id": str(self.layer.order_line_id),
            "item_id": str(self.layer.item_id),
            "item_name": self.item_name,
            "unit": self.unit,
            "quantity": money(self.layer.quantity),
            "ordered_quantity": money(self.layer.ordered_quantity),
            "value_irr": money(self.layer.value_irr),
        }
        if self.layer.lot_id is not None:
            evidence["lot_id"] = str(self.layer.lot_id)
        return evidence


def _receipt_source(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    receipt_id: uuid.UUID,
    *,
    write: bool = False,
) -> tuple[TradeOrder, TradeDocument]:
    access.require("journals", "view")
    query = select(Company.profile).where(
        Company.id == access.company_id, Company.status == "active"
    )
    profile = session.scalar(query.with_for_update(read=True) if write else query)
    if profile != "commercial":
        raise NotFoundError("commercial purchase receipt not found")
    return documents.get_document(
        session,
        access,
        kind="purchase",
        order_id=order_id,
        document_type="movement",
        document_id=receipt_id,
    )


def _validated_source(
    session: Session, access: CompanyAccess, order: TradeOrder, receipt: TradeDocument
) -> dict[str, str | None]:
    warehouse = documents.get_active_warehouse(session, access, receipt.warehouse_id)
    effective_branch = warehouse.branch_id if warehouse.branch_id is not None else order.branch_id
    if effective_branch != receipt.branch_id:
        raise ConflictError("receipt warehouse branch changed", field_name="version")
    require_branch(session, access, order.branch_id, lock=True)
    if receipt.branch_id != order.branch_id:
        require_branch(session, access, receipt.branch_id, lock=True)
    return {
        "receipt_id": str(receipt.id),
        "order_id": str(order.id),
        "order_branch_id": str(order.branch_id) if order.branch_id is not None else None,
        "document_date": receipt.document_date.isoformat(),
        "warehouse_id": str(warehouse.id),
        "warehouse_name": receipt.warehouse_name,
        "warehouse_branch_id": str(warehouse.branch_id)
        if warehouse.branch_id is not None
        else None,
        "branch_id": str(receipt.branch_id) if receipt.branch_id is not None else None,
    }


def _receipt_lines(
    session: Session, receipt: TradeDocument
) -> list[tuple[TradeDocumentLine, TradeOrderLine]]:
    query = (
        select(TradeDocumentLine, TradeOrderLine)
        .join(
            TradeOrderLine,
            and_(
                TradeOrderLine.company_id == TradeDocumentLine.company_id,
                TradeOrderLine.order_id == TradeDocumentLine.order_id,
                TradeOrderLine.id == TradeDocumentLine.order_line_id,
            ),
        )
        .where(
            TradeDocumentLine.company_id == receipt.company_id,
            TradeDocumentLine.document_id == receipt.id,
        )
        .order_by(TradeDocumentLine.position)
    )
    return list(session.execute(query).tuples())


def _valued_lines(
    session: Session,
    receipt: TradeDocument,
    costs: Sequence[LineInputValue],
) -> tuple[_ValuedLine, ...]:
    source_lines = _receipt_lines(session, receipt)
    source_ids = {line.id for line, _ in source_lines}
    values: dict[uuid.UUID, Decimal] = {}
    for index, cost in enumerate(costs):
        if cost.receipt_line_id not in source_ids or cost.receipt_line_id in values:
            raise InvalidInputError(
                "select each receipt line once", field_name=f"lines.{index}.receipt_line_id"
            )
        field = f"lines.{index}.value_irr"
        if not isinstance(cost.value_irr, str) or not _WHOLE_RIAL.fullmatch(cost.value_irr):
            raise InvalidInputError("a whole-rial value is required", field_name=field)
        value = Decimal(cost.value_irr)
        if value <= 0:
            raise InvalidInputError("receipt line value must be positive", field_name=field)
        values[cost.receipt_line_id] = value
    if not values or values.keys() != source_ids:
        raise InvalidInputError("enter a value for each receipt line", field_name="lines")
    return tuple(
        _ValuedLine(
            ReceiptLayerInput(
                receipt_line_id=line.id,
                order_line_id=order_line.id,
                item_id=order_line.item_id,
                quantity=line.quantity,
                value_irr=values[line.id],
                ordered_quantity=order_line.quantity,
                lot_id=line.lot_id,
            ),
            order_line.item_name,
            order_line.unit,
        )
        for line, order_line in source_lines
    )


def _account_mappings(
    session: Session, company_id: uuid.UUID, *, in_transit: bool = False
) -> dict[str, _AccountMapping]:
    chart.lock_chart(session, company_id, for_posting=True)
    role_sides = dict(_ROLE_SIDES)
    if in_transit:
        role_sides["goods_in_transit"] = "debit"
    query = (
        select(ChartAccountRole, ChartAccount)
        .join(
            ChartAccount,
            and_(
                ChartAccount.company_id == ChartAccountRole.company_id,
                ChartAccount.id == ChartAccountRole.account_id,
            ),
        )
        .where(ChartAccountRole.company_id == company_id, ChartAccountRole.role.in_(role_sides))
        .order_by(ChartAccountRole.role)
        .with_for_update(of=ChartAccountRole, read=True)
        .execution_options(populate_existing=True)
    )
    mappings = {
        mapping.role: _AccountMapping(account, mapping.version)
        for mapping, account in session.execute(query)
    }
    if mappings.keys() != role_sides.keys():
        raise InvalidInputError(
            "configure the inventory and goods received not invoiced accounts",
            field_name="account_mapping",
        )
    if in_transit and mappings["inventory"].account.id == mappings["goods_in_transit"].account.id:
        raise InvalidInputError(
            "configure a separate goods-in-transit account", field_name="account_mapping"
        )
    for role, line_side in role_sides.items():
        account = mappings[role].account
        if (
            not account.is_active
            or account.level != "subsidiary"
            or account.normal_balance != line_side
            or account.code.startswith("9")
        ):
            raise InvalidInputError(
                "posting roles require active inventory and clearing accounts",
                field_name="account_mapping",
            )
        if (account.detail1_required and account.detail1_type != "counterparty") or (
            account.detail2_required and account.detail2_type != "counterparty"
        ):
            raise InvalidInputError(
                "a posting account requires an unsupported detail",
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


def _journal_line(
    order: TradeOrder, line: _ValuedLine, account: ChartAccount, side: Side
) -> LineInput:
    return LineInput(
        account_id=account.id,
        side=side,
        amount=money(line.layer.value_irr),
        unit="rial",
        detail1_id=order.counterparty_id if account.detail1_type == "counterparty" else None,
        detail2_id=order.counterparty_id if account.detail2_type == "counterparty" else None,
        description=line.item_name,
    )


def _operation(record: journals.JournalRecord) -> _Operation:
    operation = record.revision.operation
    if not operation:
        raise ConflictError("receipt journal is missing its review evidence", field_name="version")
    return cast(_Operation, operation)


def _posting_record(receipt_id: uuid.UUID, record: journals.JournalRecord) -> PostingRecord:
    evidence = _operation(record)
    return PostingRecord(
        receipt_id=receipt_id,
        journal_id=record.id,
        journal_number=record.journal.number,
        number=(record.journal.approval or {}).get("source_number"),
        version=record.version,
        digest=record.digest,
        status="posted" if record.journal.posted_at is not None else "draft",
        control_evidence=evidence["control_evidence"],
        cost_evidence=evidence["cost_evidence"],
        total_irr=str(sum(int(line["value_irr"]) for line in evidence["lines"])),
        lines=evidence["lines"],
        entries=tuple(
            EntryRecord(line.account_code, line.account_title, line.side, money(line.amount_irr))
            for line in record.lines
        ),
        posted_at=record.journal.posted_at,
        in_transit=evidence.get("in_transit", False),
    )


def get_posting(
    session: Session, access: CompanyAccess, *, order_id: uuid.UUID, receipt_id: uuid.UUID
) -> PostingRecord | None:
    _receipt_source(session, access, order_id, receipt_id)
    record = journals.purchase_receipt_detail(session, access, receipt_id)
    return _posting_record(receipt_id, record) if record is not None else None


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    receipt_id: uuid.UUID,
    review: PreparationInput,
) -> PostingRecord:
    access = orders.lock_current_membership(session, access)
    access.require("inventory", "create")
    access.require("journals", "create")
    order, receipt = _receipt_source(session, access, order_id, receipt_id, write=True)
    documents.lock_order_documents(session, access.company_id, order.id)
    if review.control_confirmed is not True:
        raise InvalidInputError("confirm control has passed", field_name="control_confirmed")
    control = required_text(
        review.control_evidence, "control_evidence", maximum=MAX_EVIDENCE_LENGTH
    )
    cost = required_text(review.cost_evidence, "cost_evidence", maximum=MAX_EVIDENCE_LENGTH)
    source = _validated_source(session, access, order, receipt)
    lines = _valued_lines(session, receipt, review.lines)
    accounts = _account_mappings(session, access.company_id, in_transit=review.in_transit)
    asset_role = "goods_in_transit" if review.in_transit else "inventory"
    record = journals.prepare_purchase_receipt(
        session,
        access,
        receipt_id=receipt.id,
        expected_version=review.version,
        draft=DraftInput(
            receipt.document_date,
            receipt.branch_id,
            f"رسید خرید {receipt.id}",
            tuple(
                _journal_line(order, line, accounts[role].account, side)
                for line in lines
                for role, side in ((asset_role, "debit"), ("goods_received_not_invoiced", "credit"))
            ),
        ),
        operation={
            "policy": _POLICY,
            "source": source,
            "control_confirmed": True,
            **({"in_transit": True} if review.in_transit else {}),
            "control_evidence": control,
            "cost_evidence": cost,
            "account_mappings": _mapping_evidence(accounts),
            "lines": [line.evidence() for line in lines],
        },
    )
    return _posting_record(receipt.id, record)


def post(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    receipt_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> PostingRecord:
    access = orders.lock_current_membership(session, access)
    access.require("inventory", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    order, receipt = _receipt_source(session, access, order_id, receipt_id, write=True)
    documents.lock_order_documents(session, access.company_id, order.id)
    record = journals.purchase_receipt_detail(session, access, receipt.id)
    if record is None:
        raise NotFoundError("receipt journal draft not found")
    if record.version != version or record.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return _posting_record(receipt.id, record)

    evidence = _operation(record)
    in_transit = evidence.get("in_transit", False)
    source = _validated_source(session, access, order, receipt)
    lines = _valued_lines(
        session,
        receipt,
        tuple(
            LineInputValue(uuid.UUID(line["receipt_line_id"]), line["value_irr"])
            for line in evidence["lines"]
        ),
    )
    if evidence["source"] != source or evidence["lines"] != [line.evidence() for line in lines]:
        raise ConflictError("receipt review evidence changed", field_name="version")
    purchases.lock_order_scope(session, order)
    layers = tuple(line.layer for line in lines)
    validate_purchase_receipt_capacity(session, company_id=access.company_id, lines=layers)
    item_ids = {line.item_id for line in layers}
    warehouses = {receipt.warehouse_id}
    approval = orders.purchase_approval(session, order)
    if approval is not None:
        warehouses.add(approval.warehouse_id)
    for warehouse_id in sorted(warehouses):
        lock_stock_items(session, access.company_id, warehouse_id, item_ids)
    for position in dict.fromkeys(
        StockPosition(layer.item_id, receipt.warehouse_id, receipt.branch_id, layer.lot_id,
                      "in_transit" if in_transit else "available")
        for layer in layers
    ):
        reject_later_issue(
            session,
            access.company_id,
            position,
            receipt.document_date,
        )
    posted = journals.post(
        session,
        access,
        journal_id=record.id,
        version=version,
        approved_digest=approved_digest,
        purchase_receipt_id=receipt.id,
    )
    # The ledger acquires the fiscal locks before the chart lock. Revalidate the
    # mapping under that lock so a mismatch rolls back the journal and number.
    try:
        accounts = _account_mappings(session, access.company_id, in_transit=in_transit)
    except InvalidInputError:
        raise ConflictError(
            "receipt posting account mapping changed", field_name="version"
        ) from None
    if evidence["account_mappings"] != _mapping_evidence(accounts):
        raise ConflictError("receipt posting account mapping changed", field_name="version")
    record_purchase_receipt_layers(session, receipt=receipt, lines=layers, journal_id=posted.id)
    for layer in layers:
        post_inbound(
            session,
            company_id=access.company_id,
            kind="purchase_receipt",
            position=StockPosition(
                layer.item_id, receipt.warehouse_id, receipt.branch_id, layer.lot_id,
                "in_transit" if in_transit else "available",
            ),
            source=StockSource(
                kind=RECEIPT_SOURCE_KIND,
                document_id=receipt.id,
                line_id=layer.receipt_line_id,
                document_date=receipt.document_date,
                journal_id=posted.id,
                posted_by=access.actor.user_id,
            ),
            quantity=layer.quantity,
            value_irr=layer.value_irr,
        )
    return _posting_record(receipt.id, posted)
