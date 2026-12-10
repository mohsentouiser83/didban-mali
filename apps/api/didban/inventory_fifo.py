"""FIFO cost-lot reconstruction and consumption helpers."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .errors import require
from .inventory_models import InventoryMovement


@dataclass
class Lot:
    remaining: int
    unit_cost_irr: str


def load_lots(db: Session, company: str, item_id: str, warehouse_id: str) -> tuple[dict[str, Lot], date | None]:
    lots: dict[str, Lot] = {}
    latest = None
    for row in db.scalars(
        select(InventoryMovement)
        .where(
            InventoryMovement.company_id == company,
            InventoryMovement.item_id == item_id,
            InventoryMovement.warehouse_id == warehouse_id,
        )
        .order_by(InventoryMovement.sequence)
        .execution_options(yield_per=500)
    ):
        latest = row.date
        if row.kind in ("purchase_goods", "opening_stock", "transfer_in") or (
            row.kind == "adjustment" and row.quantity > 0
        ):
            unit_cost = row.evidence.get("unit_price_irr", "0")
            if Decimal(unit_cost) == 0 and row.quantity > 0 and Decimal(row.value_irr or "0") > 0:
                unit_cost = str((Decimal(row.value_irr) / row.quantity).quantize(Decimal("0.000001")).normalize())
            lots[row.journal_id] = Lot(row.quantity, unit_cost)
        elif row.kind == "reversal" and row.evidence.get("voucher_kind") == "warehouse_receipt":
            lots.pop(row.evidence["reversal_of"], None)
        elif row.kind in ("sale_return", "restock"):
            for layer in row.evidence.get("cost_layers", []):
                if layer["journal_id"] in lots:
                    lots[layer["journal_id"]].remaining += layer["quantity"]
        elif row.kind == "purchase_return":
            for layer in row.evidence.get("cost_layers", []):
                if layer["journal_id"] in lots:
                    lots[layer["journal_id"]].remaining -= layer["quantity"]
        elif row.kind == "reversal" and row.evidence.get("reversed_kind") in (
            "purchase_goods",
            "opening_stock",
            "transfer_in",
        ):
            if row.evidence.get("reversal_of") in lots:
                del lots[row.evidence["reversal_of"]]
        elif row.kind == "reversal" and row.evidence.get("reversed_kind") in ("sale_return", "restock"):
            for layer in row.evidence.get("cost_layers", []):
                if layer["journal_id"] in lots:
                    lots[layer["journal_id"]].remaining -= layer["quantity"]
        else:
            sign = 1 if row.kind == "reversal" else -1
            for layer in row.evidence.get("cost_layers", []):
                if layer["journal_id"] in lots:
                    lots[layer["journal_id"]].remaining += sign * layer["quantity"]
    return lots, latest


def consume_fifo(lots: dict[str, Lot], quantity: int, *, allow_negative: bool = False) -> tuple[list[dict], Decimal]:
    remaining = quantity
    total = Decimal(0)
    layers: list[dict] = []
    for journal_id, lot in lots.items():
        if lot.remaining <= 0:
            continue
        take = min(remaining, lot.remaining)
        if not take:
            continue
        layers.append({"journal_id": journal_id, "quantity": take, "unit_cost_irr": lot.unit_cost_irr})
        total += Decimal(lot.unit_cost_irr) * take
        remaining -= take
        if not remaining:
            break
    if not allow_negative:
        require(not remaining, "inventory_insufficient", "موجودی ثبت‌شده کافی نیست.", 409)
    return layers, total
