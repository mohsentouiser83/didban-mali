"""Exact valuation of invoice allocations against posted stock movements."""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Literal
from uuid import UUID

from didban.errors import InvalidInputError
from didban.trade.matching import MatchTarget, validate_match_capacity


@dataclass(frozen=True, slots=True)
class InvoiceMovementMatch:
    movement_line_id: UUID
    quantity: Decimal
    movement_quantity: Decimal
    movement_value_irr: Decimal
    allocated_quantity: Decimal


@dataclass(frozen=True, slots=True)
class InvoiceLineInput:
    quantity: Decimal
    unit_price_irr: Decimal
    order_unit_price_irr: Decimal
    matches: Sequence[InvoiceMovementMatch]


def invoice_reference_key(reference: str) -> str:
    normalized = unicodedata.normalize("NFKC", reference).casefold()
    digits = "".join(
        str(unicodedata.decimal(char)) if char.isdecimal() else char for char in normalized
    )
    return hashlib.sha256(" ".join(digits.split()).encode()).hexdigest()


def calculate_invoice_allocations(
    lines: Sequence[InvoiceLineInput],
    *,
    movement: Literal["receipt", "dispatch"],
) -> tuple[tuple[Decimal, ...], ...]:
    """Return whole-rial clearing amounts in invoice line and match order.

    The caller resolves the persisted matches to visible posted movements while
    holding the order lock. Allocated quantities come from posted invoice effects.
    """
    targets = {
        match.movement_line_id: MatchTarget(match.movement_quantity, match.allocated_quantity)
        for line in lines
        for match in line.matches
    }
    validate_match_capacity(
        (
            (
                line.quantity,
                tuple((match.movement_line_id, match.quantity) for match in line.matches),
            )
            for line in lines
        ),
        targets,
    )
    return tuple(_line_allocations(line, index, movement) for index, line in enumerate(lines))


def _line_allocations(
    line: InvoiceLineInput, index: int, movement: Literal["receipt", "dispatch"]
) -> tuple[Decimal, ...]:
    path = f"lines.{index}"
    if sum(Fraction(match.quantity) for match in line.matches) != Fraction(line.quantity):
        raise InvalidInputError(
            f"invoice line requires a full posted {movement} match",
            field_name=f"{path}.quantity",
        )
    price_field = f"{path}.unit_price_irr"
    if line.unit_price_irr != line.order_unit_price_irr:
        raise InvalidInputError(
            "invoice price differs from the order price", field_name=price_field
        )

    unit_price = Fraction(line.unit_price_irr)
    valuation = "receipt cost" if movement == "receipt" else "dispatch revenue"
    allocations: list[Decimal] = []
    for match_index, match in enumerate(line.matches):
        quantity = Fraction(match.quantity)
        carrying_value = (
            quantity * Fraction(match.movement_value_irr) / Fraction(match.movement_quantity)
        )
        if carrying_value.denominator != 1:
            raise InvalidInputError(
                f"allocated {valuation} does not equal a whole rial amount",
                field_name=f"{path}.matches.{match_index}.quantity",
            )
        if carrying_value != quantity * unit_price:
            raise InvalidInputError(
                f"invoice price differs from {valuation}", field_name=price_field
            )
        allocations.append(Decimal(carrying_value.numerator))
    return tuple(allocations)
