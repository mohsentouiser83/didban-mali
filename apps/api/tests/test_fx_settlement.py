"""Deterministic D20 settlement exchange-difference cases."""

from decimal import Decimal

import pytest

from didban.fx_settlement import calculate_exchange_difference


@pytest.mark.parametrize(
    ("direction", "expected_kind", "expected_difference"),
    [
        ("receipt", "gain", "200000"),
        ("payment", "loss", "200000"),
    ],
)
def test_full_settlement_uses_carrying_and_settlement_rates(
    direction: str, expected_kind: str, expected_difference: str
) -> None:
    result = calculate_exchange_difference(
        original_amount=Decimal("100"),
        carrying_rate_irr=Decimal("500000"),
        settlement_rate_irr=Decimal("502000"),
        direction=direction,  # type: ignore[arg-type]
    )
    assert result.carrying_irr == Decimal("50000000")
    assert result.settlement_irr == Decimal("50200000")
    assert result.difference_irr == Decimal(expected_difference)
    assert result.kind == expected_kind


def test_partial_settlement_calculates_only_the_allocated_original_amount() -> None:
    result = calculate_exchange_difference(
        original_amount=Decimal("40"),
        carrying_rate_irr=Decimal("500000"),
        settlement_rate_irr=Decimal("510000"),
        direction="receipt",
    )
    assert result.carrying_irr == Decimal("20000000")
    assert result.settlement_irr == Decimal("20400000")
    assert result.difference_irr == Decimal("400000")
    assert result.kind == "gain"
