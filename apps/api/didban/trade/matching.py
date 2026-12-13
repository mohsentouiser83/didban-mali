"""Validate exact quantity allocations between invoice and movement drafts."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext
from uuid import UUID

from didban.access.service import InvalidInputError

_WHOLE_DIGITS = 18
_DECIMAL_PLACES = 6


@dataclass(frozen=True, slots=True)
class MatchTarget:
    quantity: Decimal
    allocated: Decimal


def _require_positive_quantity(quantity: Decimal, field: str) -> None:
    if not quantity.is_finite() or quantity <= 0:
        raise InvalidInputError("match quantity must be finite and positive", field_name=field)
    if quantity.adjusted() >= _WHOLE_DIGITS or int(quantity.as_tuple().exponent) < -_DECIMAL_PLACES:
        raise InvalidInputError("invalid exact match quantity", field_name=field)


def validate_match_capacity(
    lines: Iterable[tuple[Decimal, Sequence[tuple[UUID, Decimal]]]],
    targets: Mapping[UUID, MatchTarget],
) -> None:
    """Check new allocations against each source line and the locked target quantities.

    The calling service resolves document identity, warehouse and order scope before
    using this calculation. Every target is shared across the full set of new lines.
    """
    used = {line_id: target.allocated for line_id, target in targets.items()}
    with localcontext(prec=_WHOLE_DIGITS + _DECIMAL_PLACES + 1):
        # Two quantities with up to 18 whole digits and 6 decimal places can sum
        # to 25 digits. Each intermediate sum is checked before the next addition.
        for line_index, (line_quantity, matches) in enumerate(lines):
            line_allocated = Decimal(0)
            matched: set[UUID] = set()
            for match_index, (target_id, quantity) in enumerate(matches):
                path = f"lines.{line_index}.matches.{match_index}"
                if target_id in matched:
                    raise InvalidInputError(
                        "duplicate match target", field_name=f"{path}.document_line_id"
                    )
                target = targets.get(target_id)
                if target is None:
                    raise InvalidInputError(
                        "match target not found", field_name=f"{path}.document_line_id"
                    )
                field = f"{path}.quantity"
                _require_positive_quantity(quantity, field)
                line_allocated += quantity
                if line_allocated > line_quantity:
                    raise InvalidInputError(
                        "match exceeds document line quantity", field_name=field
                    )
                used[target_id] += quantity
                if used[target_id] > target.quantity:
                    raise InvalidInputError("match exceeds target line capacity", field_name=field)
                matched.add(target_id)
