"""Landed-cost allocation and layer adjustment service (D36).

The service plans whole-rial allocations deterministically, then applies them in
the caller's approved journal transaction. It never changes an immutable layer;
remaining inventory value is represented by an adjustment and the stock balance,
while consumed value is linked to the original layer consumptions.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Literal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from didban.errors import ConflictError, InvalidInputError
from didban.persistence.inventory_ledger_models import (
    InventoryAdjustmentConsumption,
    InventoryCostLayer,
    InventoryItemProfile,
    InventoryLayerAdjustment,
    InventoryLayerConsumption,
    InventoryMovement,
    InventoryStockBalance,
    PurchaseCostDocument,
    PurchaseCostLine,
)

Basis = Literal["value", "quantity", "weight"]
_P = 50
PURCHASE_ADVANCE_SOURCE = "purchase_advance_application"
PURCHASE_VAT_SOURCE = "purchase_nonrecoverable_vat"
PURCHASE_RETURN_VAT_SOURCE = "purchase_return_vat_cost"
LINKED_PURCHASE_COST_SOURCE = "purchase_linked_cost"
PURCHASE_COST_SOURCES = (
    PURCHASE_ADVANCE_SOURCE,
    PURCHASE_VAT_SOURCE,
    PURCHASE_RETURN_VAT_SOURCE,
    LINKED_PURCHASE_COST_SOURCE,
)


@dataclass(frozen=True, slots=True)
class CostTarget:
    layer_id: uuid.UUID
    receipt_line_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class CostAllocation:
    layer_id: uuid.UUID
    receipt_line_id: uuid.UUID
    basis_amount: Decimal
    allocated_irr: Decimal
    remaining_share_irr: Decimal
    consumed_share_irr: Decimal
    remaining_quantity: Decimal
    remaining_value_irr: Decimal


@dataclass(frozen=True, slots=True)
class CostApplication:
    document_id: uuid.UUID
    lines: tuple[CostAllocation, ...]


def plan_allocations(
    session: Session,
    *,
    company_id: uuid.UUID,
    basis: Basis,
    amount_irr: Decimal,
    cost_date: date,
    targets: Sequence[CostTarget],
) -> tuple[CostAllocation, ...]:
    """Allocate a whole-rial cost across eligible receipt layers (D36)."""
    if basis not in ("value", "quantity", "weight"):
        raise InvalidInputError("unsupported purchase cost basis", field_name="basis")
    if (
        not amount_irr.is_finite()
        or amount_irr <= 0
        or amount_irr != amount_irr.to_integral_value()
    ):
        raise InvalidInputError(
            "purchase cost must be a positive whole-rial amount", field_name="amount_irr"
        )
    if not targets or len({target.layer_id for target in targets}) != len(targets):
        raise InvalidInputError("select each receipt layer once", field_name="lines")

    target_ids = {target.layer_id for target in targets}
    already_allocated = session.scalar(
        select(PurchaseCostLine.layer_id)
        .where(
            PurchaseCostLine.company_id == company_id,
            PurchaseCostLine.layer_id.in_(target_ids),
        )
        .limit(1)
    )
    if already_allocated is not None:
        raise ConflictError("a FIFO layer is already assigned to another purchase cost")
    by_layer = _load_cost_layers(session, company_id, cost_date, target_ids)
    moved = session.scalar(
        select(InventoryLayerConsumption.layer_id)
        .join(
            InventoryMovement,
            and_(
                InventoryMovement.company_id == InventoryLayerConsumption.company_id,
                InventoryMovement.id == InventoryLayerConsumption.movement_id,
            ),
        )
        .where(
            InventoryLayerConsumption.company_id == company_id,
            InventoryLayerConsumption.layer_id.in_(target_ids),
            InventoryMovement.movement_kind.in_(
                ("transfer_out", "quarantine", "release", "purchase_return")
            ),
        )
        .limit(1)
    )
    if moved is not None:
        raise ConflictError(
            "landed cost allocation for a moved receipt layer is not supported",
            field_name="lines",
        )
    returned = session.scalar(
        select(InventoryCostLayer.id)
        .join(InventoryMovement, and_(
            InventoryMovement.company_id == InventoryCostLayer.company_id,
            InventoryMovement.id == InventoryCostLayer.movement_id,
        ))
        .where(
            InventoryCostLayer.company_id == company_id,
            InventoryCostLayer.fifo_root_layer_id.in_(target_ids),
            InventoryMovement.movement_kind == "sales_return",
        )
        .limit(1)
    )
    if returned is not None:
        raise ConflictError(
            "landed cost allocation after a sales return is not supported", field_name="lines"
        )
    used = _consumed_totals(session, company_id, target_ids)
    corrections = base_cost_corrections(session, company_id, target_ids)
    bases = _allocation_bases(basis, targets, by_layer, used, corrections)
    total_basis = sum((entry[2] for entry in bases), Decimal(0))
    if total_basis <= 0:
        raise InvalidInputError("purchase cost allocation basis is empty", field_name="lines")
    return _allocate_amount(amount_irr, total_basis, bases)


def _load_cost_layers(
    session: Session, company_id: uuid.UUID, cost_date: date, target_ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[InventoryCostLayer, InventoryItemProfile]]:
    rows = session.execute(
        select(InventoryCostLayer, InventoryMovement, InventoryItemProfile)
        .join(
            InventoryMovement,
            and_(
                InventoryMovement.company_id == InventoryCostLayer.company_id,
                InventoryMovement.id == InventoryCostLayer.movement_id,
                InventoryMovement.movement_kind == "purchase_receipt",
                InventoryMovement.document_date <= cost_date,
            ),
        )
        .join(
            InventoryItemProfile,
            and_(
                InventoryItemProfile.company_id == InventoryMovement.company_id,
                InventoryItemProfile.item_id == InventoryMovement.item_id,
                InventoryItemProfile.version == InventoryMovement.profile_version,
            ),
        )
        .where(
            InventoryCostLayer.company_id == company_id,
            InventoryCostLayer.id.in_(target_ids),
        )
        .order_by(InventoryCostLayer.received_on, InventoryCostLayer.posting_sequence)
    ).all()
    by_layer = {layer.id: (layer, profile) for layer, _, profile in rows}
    if len(by_layer) != len(target_ids):
        raise InvalidInputError("select posted purchase receipt layers", field_name="lines")
    return by_layer


def _consumed_totals(
    session: Session, company_id: uuid.UUID, target_ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[Decimal, Decimal]]:
    return {
        layer_id: (Decimal(quantity), Decimal(value))
        for layer_id, quantity, value in session.execute(
            select(
                InventoryLayerConsumption.layer_id,
                func.coalesce(func.sum(InventoryLayerConsumption.quantity), 0),
                func.coalesce(func.sum(InventoryLayerConsumption.value_irr), 0),
            )
            .where(
                InventoryLayerConsumption.company_id == company_id,
                InventoryLayerConsumption.layer_id.in_(target_ids),
            )
            .group_by(InventoryLayerConsumption.layer_id)
        )
    }


def base_cost_corrections(
    session: Session, company_id: uuid.UUID, layer_ids: set[uuid.UUID],
) -> dict[uuid.UUID, tuple[Decimal, Decimal]]:
    if not layer_ids:
        return {}
    adjustment = InventoryLayerAdjustment
    rows = session.execute(
        select(
            adjustment.layer_id,
            func.sum(adjustment.remaining_share_irr),
            func.sum(adjustment.amount_irr),
        )
        .where(
            adjustment.company_id == company_id, adjustment.layer_id.in_(layer_ids),
            adjustment.adjustment_kind == "price_correction",
            adjustment.source_kind.in_(PURCHASE_COST_SOURCES),
        )
        .group_by(adjustment.layer_id)
    )
    return {layer_id: (capitalized, total) for layer_id, capitalized, total in rows}


def _allocation_bases(
    basis: Basis,
    targets: Sequence[CostTarget],
    by_layer: dict[uuid.UUID, tuple[InventoryCostLayer, InventoryItemProfile]],
    used: dict[uuid.UUID, tuple[Decimal, Decimal]],
    corrections: dict[uuid.UUID, tuple[Decimal, Decimal]],
) -> list[tuple[CostTarget, Decimal, Decimal, Decimal, Decimal]]:
    bases = []
    for target in targets:
        layer, profile = by_layer[target.layer_id]
        used_quantity, used_value = used.get(layer.id, (Decimal(0), Decimal(0)))
        remaining_quantity = layer.quantity - used_quantity
        capitalized, correction_total = corrections.get(layer.id, (Decimal(0), Decimal(0)))
        layer_cost = layer.value_irr + correction_total
        remaining_value = layer.value_irr + capitalized - used_value
        if remaining_quantity < 0 or remaining_value < 0:
            raise ConflictError("posted FIFO stock layer is inconsistent")
        if basis == "value":
            basis_amount = layer_cost
        elif basis == "quantity":
            basis_amount = layer.quantity
        else:
            if profile.weight_per_base_unit is None:
                raise InvalidInputError(
                    "weight is required on every affected item for weight allocation",
                    field_name="basis",
                )
            basis_amount = layer.quantity * profile.weight_per_base_unit
        if basis_amount <= 0:
            raise InvalidInputError("purchase cost allocation basis is empty", field_name="lines")
        bases.append((target, layer_cost, basis_amount, remaining_quantity, remaining_value))
    return bases


def _allocate_amount(
    amount_irr: Decimal,
    total_basis: Decimal,
    bases: Sequence[tuple[CostTarget, Decimal, Decimal, Decimal, Decimal]],
) -> tuple[CostAllocation, ...]:
    allocated: list[CostAllocation] = []
    previous = Fraction(0)
    cumulative_basis = Decimal(0)
    with localcontext(prec=_P):
        for index, line in enumerate(bases):
            target, layer_cost, basis_amount, remaining_quantity, remaining_value = line
            cumulative_basis += basis_amount
            if index == len(bases) - 1:
                cumulative = Fraction(int(amount_irr))
            else:
                exact = (
                    Fraction(int(amount_irr))
                    * Fraction(cumulative_basis)
                    / Fraction(total_basis)
                )
                cumulative = Fraction(_round_half_up(exact))
            share = cumulative - previous
            previous = cumulative
            remaining_share = _split_share(share, remaining_value, layer_cost)
            allocated.append(
                CostAllocation(
                    layer_id=target.layer_id,
                    receipt_line_id=target.receipt_line_id,
                    basis_amount=basis_amount,
                    allocated_irr=Decimal(share.numerator),
                    remaining_share_irr=remaining_share,
                    consumed_share_irr=Decimal(share.numerator) - remaining_share,
                    remaining_quantity=remaining_quantity,
                    remaining_value_irr=remaining_value,
                )
            )
    if previous != Fraction(int(amount_irr)):
        raise ConflictError("purchase cost allocation does not equal its document amount")
    return tuple(allocated)


def apply_allocations(
    session: Session,
    *,
    company_id: uuid.UUID,
    document_id: uuid.UUID,
    basis: Basis,
    cost_date: date,
    amount_irr: Decimal,
    reference: str,
    posted_by: uuid.UUID,
    posted_at: datetime,
    journal_id: uuid.UUID,
    source_kind: str,
    source_document_id: uuid.UUID,
    allocations: Sequence[CostAllocation],
) -> CostApplication:
    """Append layer adjustments and update remaining stock value atomically."""
    if not allocations:
        raise InvalidInputError("purchase cost requires allocation lines", field_name="lines")
    if sum((line.allocated_irr for line in allocations), Decimal(0)) != amount_irr:
        raise ConflictError("purchase cost allocation does not equal its document amount")
    document = session.scalar(
        select(PurchaseCostDocument).where(
            PurchaseCostDocument.company_id == company_id,
            PurchaseCostDocument.id == document_id,
        )
    )
    if document is None:
        raise ConflictError("purchase cost document was not found")
    if document.basis != basis or document.amount_irr != amount_irr:
        raise ConflictError("purchase cost document changed")
    for position, allocation in enumerate(allocations, start=1):
        session.add(
            PurchaseCostLine(
                company_id=company_id,
                cost_id=document_id,
                position=position,
                receipt_line_id=allocation.receipt_line_id,
                layer_id=allocation.layer_id,
                basis_amount=allocation.basis_amount,
                allocated_irr=allocation.allocated_irr,
                remaining_share_irr=allocation.remaining_share_irr,
                consumed_share_irr=allocation.consumed_share_irr,
            )
        )
        adjustment_id = uuid.uuid4()
        session.add(
            InventoryLayerAdjustment(
                id=adjustment_id,
                company_id=company_id,
                layer_id=allocation.layer_id,
                adjustment_kind="landed_cost",
                document_date=cost_date,
                amount_irr=allocation.allocated_irr,
                remaining_share_irr=allocation.remaining_share_irr,
                consumed_share_irr=allocation.consumed_share_irr,
                journal_id=journal_id,
                capitalized_quantity=(
                    allocation.remaining_quantity if allocation.remaining_share_irr > 0 else None
                ),
                source_kind=source_kind,
                source_document_id=source_document_id,
                posted_by=posted_by,
                posted_at=posted_at,
            )
        )
        update_layer_balance(
            session, company_id, allocation.layer_id, allocation.remaining_share_irr, posted_at,
        )
        _record_consumed_share(session, company_id, allocation, adjustment_id)
    session.flush()
    return CostApplication(document_id, tuple(allocations))


def _round_half_up(value: Fraction) -> int:
    return math.floor(value + Fraction(1, 2))


def _split_share(
    allocated: Fraction, remaining_value: Decimal, original_value: Decimal
) -> Decimal:
    if allocated == 0 or remaining_value == 0 or original_value == 0:
        return Decimal(0)
    return Decimal(_round_half_up(allocated * Fraction(remaining_value) / Fraction(original_value)))


def update_layer_balance(
    session: Session, company_id: uuid.UUID, layer_id: uuid.UUID,
    change: Decimal, posted_at: datetime,
) -> None:
    layer = session.get(InventoryCostLayer, layer_id)
    if layer is None:
        raise ConflictError("purchase cost layer was not found")
    balance = session.scalar(
        select(InventoryStockBalance)
        .where(
            InventoryStockBalance.company_id == company_id,
            InventoryStockBalance.item_id == layer.item_id,
            InventoryStockBalance.warehouse_id == layer.warehouse_id,
            InventoryStockBalance.branch_id.is_not_distinct_from(layer.branch_id),
            InventoryStockBalance.lot_id.is_not_distinct_from(layer.lot_id),
            InventoryStockBalance.stock_state == layer.stock_state,
            InventoryStockBalance.ownership == "owned",
        )
        .with_for_update()
    )
    if balance is None:
        raise ConflictError("purchase cost stock balance was not found")
    balance.value_irr += change
    balance.updated_at = posted_at


def _record_consumed_share(
    session: Session, company_id: uuid.UUID, allocation: CostAllocation, adjustment_id: uuid.UUID
) -> None:
    if allocation.consumed_share_irr == 0:
        return
    rows = session.execute(
        select(InventoryLayerConsumption)
        .where(
            InventoryLayerConsumption.company_id == company_id,
            InventoryLayerConsumption.layer_id == allocation.layer_id,
        )
        .order_by(InventoryLayerConsumption.movement_id)
    ).scalars().all()
    total = sum((row.value_irr for row in rows), Decimal(0))
    if total == 0:
        raise ConflictError("consumed purchase cost has no recorded layer consumption")
    previous = Decimal(0)
    for index, row in enumerate(rows):
        share = (
            allocation.consumed_share_irr - previous
            if index == len(rows) - 1
            else Decimal(
                _round_half_up(
                    Fraction(allocation.consumed_share_irr)
                    * Fraction(row.value_irr)
                    / Fraction(total)
                )
            )
        )
        previous += share
        if share:
            session.add(
                # The movement table records the journal destination for this share;
                # this link preserves which original issue received the adjustment.
                InventoryAdjustmentConsumption(
                    company_id=company_id,
                    adjustment_id=adjustment_id,
                    movement_id=row.movement_id,
                    value_irr=share,
                )
            )
