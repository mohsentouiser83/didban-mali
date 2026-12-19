"""Plan sales issues against FIFO layers and their posted inventory evidence."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from didban.errors import InvalidInputError
from didban.inventory.ledger import (
    LandedCostShare,
    StockPosition,
    lock_stock_items,
    plan_outbound,
    reject_later_issue,
)
from didban.inventory.opening import WORKFLOW as OPENING_SOURCE_KIND
from didban.inventory.reservations import check_dispatch_availability
from didban.persistence.sales_dispatch_models import SalesDispatchLine

RECEIPT_SOURCE_KIND = "purchase_receipt"
DISPATCH_SOURCE_KIND = "sales_dispatch"


@dataclass(frozen=True, slots=True)
class SalesStockLineInput:
    dispatch_line_id: UUID
    order_line_id: UUID
    item_id: UUID
    quantity: Decimal
    ordered_quantity: Decimal
    lot_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class SalesStockAllocation:
    dispatch_line_id: UUID
    layer_id: UUID
    receipt_line_id: UUID
    receipt_journal_id: UUID
    receipt_document_date: date
    quantity: Decimal
    value_irr: Decimal
    landed_cost: LandedCostShare | None = None
    moved: bool = False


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


def plan_sales_dispatch(
    session: Session,
    *,
    company_id: UUID,
    warehouse_id: UUID,
    branch_id: UUID | None,
    document_date: date,
    lines: Sequence[SalesStockLineInput],
) -> tuple[SalesStockAllocation, ...]:
    """Quote ordered quantities and ledger FIFO consumption under the caller's order lock.

    A later posted issue (D34) is reported before order capacity, as before the ledger.
    """
    item_ids = {line.item_id for line in lines}
    lock_stock_items(session, company_id, warehouse_id, item_ids)
    positions = tuple(
        StockPosition(line.item_id, warehouse_id, branch_id, line.lot_id) for line in lines
    )
    for position in dict.fromkeys(positions):
        reject_later_issue(
            session,
            company_id,
            position,
            document_date,
        )
    _validate_order_capacity(session, company_id, lines)
    planned = plan_outbound(
        session,
        company_id=company_id,
        document_date=document_date,
        lines=tuple(
            (position, line.quantity) for position, line in zip(positions, lines, strict=True)
        ),
    )
    demand_by_position: dict[StockPosition, list[tuple[UUID, Decimal, str]]] = defaultdict(list)
    for index, (position, line) in enumerate(zip(positions, lines, strict=True)):
        demand_by_position[position].append(
            (line.order_line_id, line.quantity, f"lines.{index}.quantity")
        )
    for position, demand in demand_by_position.items():
        check_dispatch_availability(session, company_id, position, demand)

    allocations: list[SalesStockAllocation] = []
    for index, (line, consumptions) in enumerate(zip(lines, planned, strict=True)):
        for consumption in consumptions:
            if (
                consumption.source_kind not in {
                    RECEIPT_SOURCE_KIND, OPENING_SOURCE_KIND, "stocktake_surplus",
                }
                or consumption.journal_id is None
            ):
                raise InvalidInputError(
                    "receipt inventory debit evidence is unavailable",
                    field_name=f"lines.{index}.quantity",
                )
            allocations.append(
                SalesStockAllocation(
                    dispatch_line_id=line.dispatch_line_id,
                    layer_id=consumption.layer_id,
                    receipt_line_id=consumption.source_line_id,
                    receipt_journal_id=consumption.journal_id,
                    receipt_document_date=consumption.received_on,
                    quantity=consumption.quantity,
                    value_irr=consumption.value_irr,
                    landed_cost=consumption.landed_cost,
                    moved=consumption.moved,
                )
            )
    return tuple(allocations)
