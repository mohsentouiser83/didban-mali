"""Persist purchase receipt layers inside their approved journal transaction."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from didban.errors import InvalidInputError
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.trade_document_models import TradeDocument


@dataclass(frozen=True, slots=True)
class ReceiptLayerInput:
    receipt_line_id: UUID
    order_line_id: UUID
    item_id: UUID
    quantity: Decimal
    value_irr: Decimal
    ordered_quantity: Decimal
    lot_id: UUID | None = None


def received_quantities_query(company_id: UUID) -> Select[tuple[UUID, Decimal]]:
    layer = PurchaseReceiptLayer
    return (
        select(layer.order_line_id, func.sum(layer.quantity).label("received_quantity"))
        .where(layer.company_id == company_id)
        .group_by(layer.order_line_id)
    )


def validate_purchase_receipt_capacity(
    session: Session, *, company_id: UUID, lines: Sequence[ReceiptLayerInput]
) -> None:
    """Check posted and proposed quantities while holding the trade order lock."""
    query = received_quantities_query(company_id).where(
        PurchaseReceiptLayer.order_line_id.in_({line.order_line_id for line in lines}),
    )
    received = {line_id: quantity for line_id, quantity in session.execute(query)}
    # Each input can have 18 whole digits and 6 decimal places. The extra digit
    # allows an exact sum when testing a candidate that could exceed capacity.
    with localcontext(prec=25):
        for index, line in enumerate(lines):
            total = received.get(line.order_line_id, Decimal(0)) + line.quantity
            if total > line.ordered_quantity:
                raise InvalidInputError(
                    "receipt exceeds remaining ordered quantity",
                    field_name=f"lines.{index}.quantity",
                )
            received[line.order_line_id] = total


def record_purchase_receipt_layers(
    session: Session,
    *,
    receipt: TradeDocument,
    lines: Sequence[ReceiptLayerInput],
    journal_id: UUID,
) -> None:
    """Append one immutable inventory layer per line of an approved receipt."""
    session.add_all(
        PurchaseReceiptLayer(
            company_id=receipt.company_id,
            receipt_line_id=line.receipt_line_id,
            receipt_id=receipt.id,
            order_id=receipt.order_id,
            order_line_id=line.order_line_id,
            item_id=line.item_id,
            warehouse_id=receipt.warehouse_id,
            branch_id=receipt.branch_id,
            document_date=receipt.document_date,
            quantity=line.quantity,
            value_irr=line.value_irr,
            journal_id=journal_id,
        )
        for line in lines
    )
