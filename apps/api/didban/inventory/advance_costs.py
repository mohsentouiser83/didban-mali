"""Transfer a supplier advance's historical rate into approved purchase cost."""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError
from didban.inventory.costing import (
    PURCHASE_ADVANCE_SOURCE,
    base_cost_corrections,
    update_layer_balance,
)
from didban.inventory.ledger import lock_stock_items
from didban.ledger.journal_inputs import LineInput
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.receipt_evidence import posted_inventory_debits
from didban.persistence.inventory_ledger_models import (
    InventoryCostLayer,
    InventoryLayerAdjustment,
    InventoryLayerConsumption,
    InventoryMovement,
)
from didban.persistence.journal_models import Journal
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoiceAllocation,
    PurchaseInvoicePayable,
)


@dataclass(frozen=True, slots=True)
class LayerCost:
    layer_id: uuid.UUID
    receipt_line_id: uuid.UUID
    receipt_journal_id: uuid.UUID
    receipt_version: int
    receipt_position: int
    cost: Decimal
    leg: LedgerLeg
    amount: int

    def evidence(self) -> dict:
        return {
            "layer_id": str(self.layer_id),
            "receipt_line_id": str(self.receipt_line_id),
            "receipt_journal_id": str(self.receipt_journal_id),
            "receipt_version": self.receipt_version,
            "receipt_position": self.receipt_position,
            "amount_irr": str(self.amount),
            "prior_cost_irr": str(int(self.cost)),
        }


def plan(
    session: Session,
    access: CompanyAccess,
    payable: PurchaseInvoicePayable,
    day: date,
    difference: int,
) -> tuple[LayerCost, ...]:
    allocation, layer, movement = PurchaseInvoiceAllocation, InventoryCostLayer, InventoryMovement
    matches = session.execute(
        select(allocation, layer, movement)
        .join(movement, and_(
            movement.company_id == allocation.company_id,
            movement.source_line_id == allocation.receipt_line_id,
            movement.movement_kind == "purchase_receipt",
        ))
        .join(layer, and_(
            layer.company_id == movement.company_id, layer.movement_id == movement.id,
        ))
        .where(
            allocation.company_id == access.company_id, allocation.invoice_id == payable.invoice_id,
        )
        .order_by(allocation.invoice_line_id, allocation.receipt_line_id)
    ).all()
    if (
        not matches or len({stock.id for _, stock, _ in matches}) != len(matches)
        or sum(match.cleared_irr for match, _, _ in matches) != payable.amount_irr
        or any(
            move.document_date != day or match.quantity != stock.quantity
            or match.cleared_irr != stock.value_irr for match, stock, move in matches
        )
    ):
        raise InvalidInputError(
            "different rates require complete receipts on the invoice and application date",
            field_name="invoice_id",
        )
    warehouses = defaultdict(set)
    for _, stock, _ in matches:
        warehouses[stock.warehouse_id].add(stock.item_id)
    for warehouse, items in sorted(warehouses.items()):
        lock_stock_items(session, access.company_id, warehouse, items)
    layers = {stock.id for _, stock, _ in matches}
    if session.scalar(select(InventoryLayerConsumption.layer_id).where(
        InventoryLayerConsumption.company_id == access.company_id,
        InventoryLayerConsumption.layer_id.in_(layers),
    ).limit(1)) is not None:
        raise ConflictError(
            "apply the historical advance before issuing goods from these receipts",
            field_name="invoice_id",
        )
    corrections = base_cost_corrections(session, access.company_id, layers)
    debits = posted_inventory_debits(
        session, access.company_id, {match.receipt_line_id for match, _, _ in matches},
    )
    result = []
    cumulative = previous = 0
    for match, stock, _ in matches:
        debit = debits.get(match.receipt_line_id)
        if debit is None:
            raise ConflictError("the original inventory debit is unavailable")
        cumulative += int(match.cleared_irr)
        exact = Fraction(difference * cumulative, int(payable.amount_irr))
        share = math.floor(exact + Fraction(1, 2))
        value = share - previous
        previous = share
        cost = stock.value_irr + corrections.get(stock.id, 0)
        if cost + value <= 0:
            raise InvalidInputError(
                "adjusted layer cost must stay positive", field_name="amount_irr",
            )
        if value:
            result.append(LayerCost(
                stock.id, match.receipt_line_id, debit.journal_id, debit.version, debit.position,
                cost, LedgerLeg.from_line(debit), value,
            ))
    return tuple(result)


def journal_lines(costs: tuple[LayerCost, ...]) -> tuple[LineInput, ...]:
    by_leg = defaultdict(int)
    for cost in costs:
        by_leg[cost.leg] += cost.amount
    return tuple(
        line
        for leg, amount in by_leg.items()
        for line in leg.whole_rial_lines(abs(amount), "debit" if amount > 0 else "credit")
    )


def apply(
    session: Session,
    access: CompanyAccess,
    application_id: uuid.UUID,
    journal: Journal,
    day: date,
    costs: tuple[LayerCost, ...],
) -> None:
    posted_at = journal.posted_at
    if posted_at is None:
        raise ConflictError("post the advance application before applying its purchase costs")
    for cost in costs:
        amount = Decimal(cost.amount)
        session.add(InventoryLayerAdjustment(
            id=uuid.uuid4(), company_id=access.company_id, layer_id=cost.layer_id,
            adjustment_kind="price_correction", document_date=day,
            amount_irr=amount, remaining_share_irr=amount, consumed_share_irr=Decimal(0),
            journal_id=journal.id, source_kind=PURCHASE_ADVANCE_SOURCE,
            source_document_id=application_id,
            posted_by=access.actor.user_id, posted_at=posted_at,
        ))
        update_layer_balance(session, access.company_id, cost.layer_id, amount, posted_at)
    session.flush()
