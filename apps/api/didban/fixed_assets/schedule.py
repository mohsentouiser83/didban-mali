"""Cumulative depreciation on a service-year basis, rounded only at the reporting date."""

from datetime import date
from fractions import Fraction

from didban.company import jalali
from didban.errors import InvalidInputError


def prorate(base: int, elapsed: int, life: int) -> int:
    return (2 * base * min(elapsed, life) + life) // (2 * life) if life else 0


def _year_lengths(start: date, life: int) -> list[int]:
    """The last service year may be short. Clamp Esfand 30 in non-leap years."""
    first = jalali.from_gregorian(start)
    lengths = []
    previous = start
    year = first.year
    while life:
        year += 1
        if year > jalali.MAX_YEAR:
            raise InvalidInputError("useful life exceeds calendar coverage", field_name="life_days")
        day = min(first.day, jalali.month_length(year, first.month))
        anniversary = jalali.to_gregorian(jalali.JalaliDate(year, first.month, day))
        days = min(life, (anniversary - previous).days)
        lengths.append(days)
        life -= days
        previous = anniversary
    return lengths


def validate_life(start: date, life: int) -> None:
    _year_lengths(start, life)


def target(
    method: str, start: date, life: int, elapsed: int, carrying: int, residual: int,
) -> int:
    base = max(0, carrying - residual)
    if elapsed <= 0 or not life or not base:
        return 0
    if method == "straight_line":
        return prorate(base, elapsed, life)
    lengths = _year_lengths(start, life)
    if elapsed >= life:
        return base
    years = len(lengths)
    # Keep fractional rials until the cumulative target is known.
    weight = years * (years + 1) // 2
    total = Fraction(0)
    for index, days in enumerate(lengths):
        if elapsed <= 0:
            break
        remaining = base - total
        if index == years - 1:
            annual = remaining
        elif method == "sum_of_years":
            annual = Fraction(base * (years - index), weight)
        else:
            multiplier = 2 if method == "double_declining" else 1
            annual = (carrying - total) * multiplier / years
        total += min(annual, remaining) * Fraction(min(elapsed, days), days)
        elapsed -= days
    return int(total + Fraction(1, 2))
