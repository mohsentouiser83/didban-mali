"""Plan the exact FIFO stock effect of a purchase-backed sales dispatch."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from uuid import UUID

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from didban.errors import ConflictError, InvalidInputError
from didban.inventory.fifo import FifoLayer, InsufficientStockError, allocate_fifo
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal
from didban.persistence.sales_dispatch_models import (
    SalesDispatchAllocation,
    SalesDispatchLine,
    SalesDispatchPosted,
)
from didban.persistence.trade_document_models import TradeDocumentLine


@dataclass(frozen=True, slots=True)
class SalesStockLineInput:
    dispatch_line_id: UUID
    order_line_id: UUID
    item_id: UUID
    quantity: Decimal
    ordered_quantity: Decimal


@dataclass(frozen=True, slots=True)
class SalesStockAllocation:
    dispatch_line_id: UUID
    receipt_line_id: UUID
    receipt_journal_id: UUID
    receipt_document_date: date
    quantity: Decimal
    value_irr: Decimal


def lock_stock_items(
    session: Session, company_id: UUID, warehouse_id: UUID, item_ids: Iterable[UUID]
) -> None:
    """Serialize stock writes by physical warehouse and item across different orders."""
    for item_id in sorted(set(item_ids)):
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:stock, 0))"),
            {"stock": f"didban.inventory.stock:{company_id}:{warehouse_id}:{item_id}"},
        )


def reject_earlier_stock_date(
    session: Session,
    company_id: UUID,
    warehouse_id: UUID,
    item_ids: Iterable[UUID],
    document_date: date,
) -> None:
    """Preserve later posted FIFO issues for the locked physical stock."""
    later_issue = session.scalar(
        select(SalesDispatchPosted.dispatch_id)
        .join(
            SalesDispatchLine,
            and_(
                SalesDispatchLine.company_id == SalesDispatchPosted.company_id,
                SalesDispatchLine.dispatch_id == SalesDispatchPosted.dispatch_id,
            ),
        )
        .where(
            SalesDispatchPosted.company_id == company_id,
            SalesDispatchPosted.warehouse_id == warehouse_id,
            SalesDispatchPosted.document_date > document_date,
            SalesDispatchLine.item_id.in_(set(item_ids)),
        )
        .limit(1)
    )
    if later_issue is not None:
        raise ConflictError(
            "later FIFO issue already posted for this stock", field_name="document_date"
        )


def _validate_order_capacity(
    session: Session, company_id: UUID, lines: Sequence[SalesStockLineInput]
) -> None:
    posted = (
        select(SalesDispatchLine.order_line_id, func.sum(SalesDispatchLine.quantity))
        .where(
            SalesDispatchLine.company_id == company_id,
            SalesDispatchLine.order_line_id.in_({line.order_line_id for line in lines}),
        )
        .group_by(SalesDispatchLine.order_line_id)
    )
    delivered = {key: quantity for key, quantity in session.execute(posted)}
    with localcontext(prec=25):
        for index, line in enumerate(lines):
            field = f"lines.{index}.quantity"
            if not line.quantity.is_finite() or line.quantity <= 0:
                raise InvalidInputError("dispatch quantity must be positive", field_name=field)
            total = delivered.get(line.order_line_id, Decimal(0)) + line.quantity
            if total > line.ordered_quantity:
                raise InvalidInputError(
                    "dispatch exceeds remaining ordered quantity", field_name=field
                )
            delivered[line.order_line_id] = total


def _receipt_layers(
    session: Session,
    company_id: UUID,
    warehouse_id: UUID,
    branch_id: UUID | None,
    document_date: date,
    item_ids: set[UUID],
) -> dict[UUID, PurchaseReceiptLayer]:
    layers = (
        select(PurchaseReceiptLayer)
        .join(
            Journal,
            and_(
                Journal.company_id == PurchaseReceiptLayer.company_id,
                Journal.id == PurchaseReceiptLayer.journal_id,
            ),
        )
        .join(
            TradeDocumentLine,
            and_(
                TradeDocumentLine.company_id == PurchaseReceiptLayer.company_id,
                TradeDocumentLine.id == PurchaseReceiptLayer.receipt_line_id,
            ),
        )
        .where(
            PurchaseReceiptLayer.company_id == company_id,
            PurchaseReceiptLayer.warehouse_id == warehouse_id,
            PurchaseReceiptLayer.branch_id == branch_id,
            PurchaseReceiptLayer.document_date <= document_date,
            PurchaseReceiptLayer.item_id.in_(item_ids),
            Journal.posted_at.is_not(None),
        )
        .order_by(PurchaseReceiptLayer.document_date, Journal.sequence, TradeDocumentLine.position)
    )
    return {layer.receipt_line_id: layer for layer in session.scalars(layers)}


def _used_layers(
    session: Session, company_id: UUID, document_date: date, receipt_ids: Iterable[UUID]
) -> dict[UUID, tuple[Decimal, Decimal]]:
    used = (
        select(
            SalesDispatchAllocation.receipt_line_id,
            func.sum(SalesDispatchAllocation.quantity),
            func.sum(SalesDispatchAllocation.cost_irr),
        )
        .join(
            SalesDispatchLine,
            and_(
                SalesDispatchLine.company_id == SalesDispatchAllocation.company_id,
                SalesDispatchLine.dispatch_line_id == SalesDispatchAllocation.dispatch_line_id,
            ),
        )
        .join(
            SalesDispatchPosted,
            and_(
                SalesDispatchPosted.company_id == SalesDispatchLine.company_id,
                SalesDispatchPosted.dispatch_id == SalesDispatchLine.dispatch_id,
            ),
        )
        .where(
            SalesDispatchAllocation.company_id == company_id,
            SalesDispatchAllocation.receipt_line_id.in_(set(receipt_ids)),
            SalesDispatchPosted.document_date <= document_date,
        )
        .group_by(SalesDispatchAllocation.receipt_line_id)
    )
    return {layer_id: (quantity, cost) for layer_id, quantity, cost in session.execute(used)}


def _available_layers(
    receipts: dict[UUID, PurchaseReceiptLayer], used: dict[UUID, tuple[Decimal, Decimal]]
) -> dict[UUID, dict[UUID, FifoLayer]]:
    balances: dict[UUID, dict[UUID, FifoLayer]] = {}
    with localcontext(prec=25):
        for sequence, (layer_id, receipt) in enumerate(receipts.items(), start=1):
            used_quantity, used_cost = used.get(layer_id, (Decimal(0), Decimal(0)))
            quantity = receipt.quantity - used_quantity
            cost = Fraction(receipt.value_irr) - Fraction(used_cost)
            if quantity < 0 or cost < 0 or (quantity == 0) != (cost == 0):
                raise ConflictError("posted FIFO stock layer is inconsistent")
            if quantity > 0:
                balances.setdefault(receipt.item_id, {})[layer_id] = FifoLayer(
                    layer_id, receipt.document_date, sequence, quantity, cost
                )
    return balances


def _allocate_lines(
    lines: Sequence[SalesStockLineInput],
    receipts: dict[UUID, PurchaseReceiptLayer],
    balances: dict[UUID, dict[UUID, FifoLayer]],
) -> tuple[SalesStockAllocation, ...]:
    allocations: list[SalesStockAllocation] = []
    for index, line in enumerate(lines):
        layers = balances.get(line.item_id, {})
        field = f"lines.{index}.quantity"
        try:
            shares = allocate_fifo(layers.values(), line.quantity)
        except InsufficientStockError as exc:
            raise InvalidInputError("insufficient eligible FIFO stock", field_name=field) from exc
        for share in shares:
            if share.cost_irr.denominator != 1:
                raise InvalidInputError(
                    "FIFO cost does not equal a whole rial amount", field_name=field
                )
            receipt = receipts[share.layer_id]
            allocations.append(
                SalesStockAllocation(
                    dispatch_line_id=line.dispatch_line_id,
                    receipt_line_id=share.layer_id,
                    receipt_journal_id=receipt.journal_id,
                    receipt_document_date=receipt.document_date,
                    quantity=share.quantity,
                    value_irr=Decimal(share.cost_irr.numerator),
                )
            )
            if share.remaining_quantity == 0:
                del layers[share.layer_id]
            else:
                layers[share.layer_id] = replace(
                    layers[share.layer_id],
                    remaining_quantity=share.remaining_quantity,
                    remaining_cost_irr=share.remaining_cost_irr,
                )
    return tuple(allocations)


def plan_sales_dispatch(
    session: Session,
    *,
    company_id: UUID,
    warehouse_id: UUID,
    branch_id: UUID | None,
    document_date: date,
    lines: Sequence[SalesStockLineInput],
) -> tuple[SalesStockAllocation, ...]:
    """Quote ordered quantities and FIFO clearing under the caller's order lock."""
    item_ids = {line.item_id for line in lines}
    lock_stock_items(session, company_id, warehouse_id, item_ids)
    reject_earlier_stock_date(session, company_id, warehouse_id, item_ids, document_date)
    _validate_order_capacity(session, company_id, lines)
    receipts = _receipt_layers(
        session, company_id, warehouse_id, branch_id, document_date, item_ids
    )
    used = _used_layers(session, company_id, document_date, receipts)
    return _allocate_lines(lines, receipts, _available_layers(receipts, used))
