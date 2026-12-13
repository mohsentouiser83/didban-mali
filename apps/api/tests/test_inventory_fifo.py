from dataclasses import replace
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from uuid import UUID

import pytest

from didban.inventory.fifo import (
    FifoLayer,
    InsufficientStockError,
    UnsupportedLayerCostError,
    allocate_fifo,
)


def layer(sequence: int, day: int, quantity: str, cost_irr: int | None) -> FifoLayer:
    return FifoLayer(
        layer_id=UUID(int=sequence),
        received_on=date(2026, 12, day),
        receipt_sequence=sequence,
        remaining_quantity=Decimal(quantity),
        remaining_cost_irr=None if cost_irr is None else Fraction(cost_irr),
    )


def test_uses_receipt_date_then_receipt_sequence_across_partial_layers() -> None:
    oldest = layer(3, 10, "1.25", 500)
    earlier = layer(1, 11, "0.5", 250)
    later = layer(2, 11, "1.25", 1000)

    allocations = allocate_fifo([later, earlier, oldest], Decimal("2"))

    assert [row.layer_id for row in allocations] == [
        oldest.layer_id,
        earlier.layer_id,
        later.layer_id,
    ]
    assert [row.quantity for row in allocations] == [
        Decimal("1.25"),
        Decimal("0.5"),
        Decimal("0.25"),
    ]
    assert [row.cost_irr for row in allocations] == [500, 250, 200]
    assert [row.remaining_quantity for row in allocations] == [0, 0, Decimal("1")]
    assert [row.remaining_cost_irr for row in allocations] == [0, 0, 800]


def test_repeated_fractional_issues_conserve_exact_source_value() -> None:
    receipt = layer(1, 11, "0.3", 100)
    open_layer = receipt
    total_issued_cost = Fraction(0)

    for _ in range(3):
        (allocation,) = allocate_fifo([open_layer], Decimal("0.1"))
        assert allocation.cost_irr == Fraction(100, 3)
        open_layer = replace(
            open_layer,
            remaining_quantity=allocation.remaining_quantity,
            remaining_cost_irr=allocation.remaining_cost_irr,
        )
        total_issued_cost += allocation.cost_irr

    assert open_layer.remaining_quantity == open_layer.remaining_cost_irr == 0
    assert total_issued_cost == receipt.remaining_cost_irr


def test_quantity_subtraction_does_not_depend_on_ambient_decimal_precision() -> None:
    receipt = layer(1, 11, "1000.000001", 100)

    with localcontext(prec=3):
        (allocation,) = allocate_fifo([receipt], Decimal("0.000002"))

    assert allocation.remaining_quantity == Decimal("999.999999")
    assert allocation.cost_irr == Fraction(200, 1_000_000_001)


def test_unknown_cost_blocks_its_layer_but_known_zero_cost_can_be_issued() -> None:
    known = layer(1, 11, "1", 0)
    unknown = layer(2, 11, "1", None)

    (allocation,) = allocate_fifo([unknown, known], Decimal("1"))
    assert allocation.cost_irr == 0
    with pytest.raises(UnsupportedLayerCostError):
        allocate_fifo([known, unknown], Decimal("1.1"))


def test_insufficient_stock_yields_no_partial_allocation() -> None:
    receipt = layer(1, 11, "1", 100)

    with pytest.raises(InsufficientStockError):
        allocate_fifo([receipt], Decimal("1.1"))

    assert receipt.remaining_quantity == 1
    assert receipt.remaining_cost_irr == 100


@pytest.mark.parametrize("quantity", ["0", "-1", "NaN", "Infinity"])
def test_rejects_invalid_issue_quantity(quantity: str) -> None:
    with pytest.raises(ValueError, match="issue quantity"):
        allocate_fifo([], Decimal(quantity))


def test_rejects_duplicate_layers_and_ambiguous_receipt_order() -> None:
    receipt = layer(1, 11, "1", 100)
    another_layer = replace(receipt, layer_id=UUID(int=2))

    for duplicate in (receipt, another_layer):
        with pytest.raises(ValueError, match="duplicate FIFO layer"):
            allocate_fifo([receipt, duplicate], Decimal("1"))
