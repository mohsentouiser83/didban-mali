"""Exact FIFO allocation over eligible receipt layers for one stock balance."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from uuid import UUID


@dataclass(frozen=True, slots=True)
class FifoLayer:
    layer_id: UUID
    received_on: date
    receipt_sequence: int
    remaining_quantity: Decimal
    remaining_cost_irr: Fraction | None


@dataclass(frozen=True, slots=True)
class FifoAllocation:
    layer_id: UUID
    quantity: Decimal
    cost_irr: Fraction
    remaining_quantity: Decimal
    remaining_cost_irr: Fraction


class InsufficientStockError(ValueError):
    """Eligible layers do not have enough quantity to fill the issue."""


class UnsupportedLayerCostError(ValueError):
    """An issue needs a layer whose cost is unknown."""


def allocate_fifo(layers: Iterable[FifoLayer], quantity: Decimal) -> tuple[FifoAllocation, ...]:
    """Plan an issue without mutating its layers or rounding an exact cost share.

    The caller supplies locked, eligible, open layers for the item and stock
    balance at the event cutoff. ``receipt_sequence`` is the stable tie-breaker
    for layers with the same receipt date. Cost shares may contain fractional
    rials and require an approved whole-rial posting policy at the ledger boundary.
    """
    if not quantity.is_finite() or quantity <= 0:
        raise ValueError("issue quantity must be finite and positive")

    ordered = sorted(layers, key=lambda layer: (layer.received_on, layer.receipt_sequence))
    _validate_layers(ordered)
    quantities = [quantity, *(layer.remaining_quantity for layer in ordered)]
    # Subtract at the finest scale of the inputs regardless of the caller's context.
    scale_exponent = min(int(value.as_tuple().exponent) for value in quantities)
    precision = max(value.adjusted() for value in quantities) - scale_exponent + 1

    allocations: list[FifoAllocation] = []
    outstanding = quantity
    with localcontext(prec=precision):
        for layer in ordered:
            if layer.remaining_cost_irr is None:
                raise UnsupportedLayerCostError(f"missing FIFO cost for layer {layer.layer_id}")
            taken = min(outstanding, layer.remaining_quantity)
            cost = layer.remaining_cost_irr * Fraction(taken) / Fraction(layer.remaining_quantity)
            allocations.append(
                FifoAllocation(
                    layer_id=layer.layer_id,
                    quantity=taken,
                    cost_irr=cost,
                    remaining_quantity=layer.remaining_quantity - taken,
                    remaining_cost_irr=layer.remaining_cost_irr - cost,
                )
            )
            outstanding -= taken
            if outstanding == 0:
                return tuple(allocations)
    raise InsufficientStockError("insufficient eligible FIFO stock")


def _validate_layers(layers: list[FifoLayer]) -> None:
    identities: set[UUID] = set()
    receipt_order: set[tuple[date, int]] = set()
    for layer in layers:
        order_key = (layer.received_on, layer.receipt_sequence)
        if layer.layer_id in identities or order_key in receipt_order:
            raise ValueError("duplicate FIFO layer identity or receipt order")
        if not layer.remaining_quantity.is_finite() or layer.remaining_quantity <= 0:
            raise ValueError("remaining layer quantity must be finite and positive")
        if layer.remaining_cost_irr is not None and layer.remaining_cost_irr < 0:
            raise ValueError("remaining layer cost must be nonnegative")
        identities.add(layer.layer_id)
        receipt_order.add(order_key)
