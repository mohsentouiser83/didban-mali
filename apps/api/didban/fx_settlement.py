"""Deterministic settlement exchange-difference calculations (D20)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Literal

from didban.errors import InvalidInputError

SettlementDirection = Literal["receipt", "payment"]


@dataclass(frozen=True)
class ExchangeDifference:
    original_amount: Decimal
    carrying_rate_irr: Decimal
    settlement_rate_irr: Decimal
    carrying_irr: Decimal
    settlement_irr: Decimal
    difference_irr: Decimal
    kind: Literal["gain", "loss", "none"]


def calculate_exchange_difference(
    *,
    original_amount: Decimal,
    carrying_rate_irr: Decimal,
    settlement_rate_irr: Decimal,
    direction: SettlementDirection,
) -> ExchangeDifference:
    """Calculate one allocation's FX difference without posting it.

    ``difference_irr`` is the change in the counterparty carrying amount. For a
    receipt, a higher settlement rate is a gain; for a payment, a higher rate is
    a loss. The function uses Decimal arithmetic and never rounds silently.
    """
    if original_amount <= 0 or carrying_rate_irr <= 0 or settlement_rate_irr <= 0:
        raise InvalidInputError("FX amounts and rates must be positive")
    with localcontext() as context:
        context.prec = 65
        carrying = original_amount * carrying_rate_irr
        settled = original_amount * settlement_rate_irr
        raw = settled - carrying if direction == "receipt" else carrying - settled
    kind: Literal["gain", "loss", "none"] = "gain" if raw > 0 else "loss" if raw < 0 else "none"
    return ExchangeDifference(
        original_amount=original_amount,
        carrying_rate_irr=carrying_rate_irr,
        settlement_rate_irr=settlement_rate_irr,
        carrying_irr=carrying,
        settlement_irr=settled,
        difference_irr=abs(raw),
        kind=kind,
    )
