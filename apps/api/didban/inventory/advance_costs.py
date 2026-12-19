"""Transfer a supplier advance's historical rate into approved purchase cost."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import InvalidInputError
from didban.inventory import receipt_costs
from didban.persistence.inventory_ledger_models import InventoryCostLayer, InventoryMovement
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoiceAllocation,
    PurchaseInvoicePayable,
)


def plan(
    session: Session,
    access: CompanyAccess,
    payable: PurchaseInvoicePayable,
    day: date,
    advance_day: date,
    branch_id: uuid.UUID | None,
    difference: int,
) -> tuple[receipt_costs.LayerCost, ...]:
    allocation, layer, movement = PurchaseInvoiceAllocation, InventoryCostLayer, InventoryMovement
    matches = session.execute(
        select(allocation, layer, movement)
        .join(
            movement,
            and_(
                movement.company_id == allocation.company_id,
                movement.source_line_id == allocation.receipt_line_id,
                movement.movement_kind == "purchase_receipt",
            ),
        )
        .join(
            layer,
            and_(
                layer.company_id == movement.company_id,
                layer.movement_id == movement.id,
            ),
        )
        .where(
            allocation.company_id == access.company_id,
            allocation.invoice_id == payable.invoice_id,
        )
        .order_by(allocation.invoice_line_id, allocation.receipt_line_id)
    ).all()
    if (
        not matches
        or len({stock.id for _, stock, _ in matches}) != len(matches)
        or sum(match.cleared_irr for match, _, _ in matches) != payable.amount_irr
        or any(
            not advance_day <= move.document_date <= day
            or match.quantity != stock.quantity
            or match.cleared_irr != stock.value_irr
            for match, stock, move in matches
        )
    ):
        raise InvalidInputError(
            "different rates require complete matched receipts dated on or after the advance",
            field_name="invoice_id",
        )
    amounts = receipt_costs.apportioned(difference, [match.cleared_irr for match, _, _ in matches])
    return receipt_costs.plan(
        session,
        access,
        day=day,
        branch_id=branch_id,
        linked=True,
        shares={
            match.receipt_line_id: amount
            for (match, _, _), amount in zip(
                matches,
                amounts,
                strict=True,
            )
        },
    )
