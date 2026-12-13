from decimal import Decimal, localcontext
from uuid import UUID

import pytest

from didban.access.service import InvalidInputError
from didban.trade.matching import MatchTarget, validate_match_capacity

FIRST = UUID(int=1)
SECOND = UUID(int=2)


def test_fails_when_multiple_allocations_exceed_own_line_quantity() -> None:
    targets = {line_id: MatchTarget(Decimal("0.3"), Decimal(0)) for line_id in (FIRST, SECOND)}
    matches = [(FIRST, Decimal("0.16")), (SECOND, Decimal("0.15"))]

    with pytest.raises(InvalidInputError, match="exceeds document line") as error:
        validate_match_capacity([(Decimal("0.3"), matches)], targets)

    assert error.value.field_name == "lines.0.matches.1.quantity"


def test_checks_existing_and_new_allocations_at_exact_quantity_precision() -> None:
    targets = {FIRST: MatchTarget(Decimal("999999999999999999.999999"), Decimal("0.000001"))}
    quantity = Decimal("999999999999999999.999998")
    lines = [(quantity, [(FIRST, quantity)])]

    with localcontext(prec=3):
        validate_match_capacity(lines, targets)
        with pytest.raises(InvalidInputError, match="exceeds target line capacity") as error:
            validate_match_capacity([*lines, (Decimal(1), [(FIRST, Decimal("0.000001"))])], targets)

    assert error.value.field_name == "lines.1.matches.0.quantity"


def test_rejects_duplicate_target_within_one_source_line() -> None:
    targets = {FIRST: MatchTarget(Decimal(3), Decimal(0))}
    matches = [(FIRST, Decimal(1)), (FIRST, Decimal(1))]

    with pytest.raises(InvalidInputError, match="duplicate match target") as error:
        validate_match_capacity([(Decimal(3), matches)], targets)

    assert error.value.field_name == "lines.0.matches.1.document_line_id"


@pytest.mark.parametrize("raw", ["0", "-1", "NaN", "Infinity", "0.0000001", "1000000000000000000"])
def test_rejects_invalid_exact_match_quantities(raw: str) -> None:
    targets = {FIRST: MatchTarget(Decimal(3), Decimal(0))}

    with pytest.raises(InvalidInputError) as error:
        validate_match_capacity([(Decimal(3), [(FIRST, Decimal(raw))])], targets)

    assert error.value.field_name == "lines.0.matches.0.quantity"
