"""Jalali (Solar Hijri) calendar conversion for financial dates.

Uses the arithmetic leap-year breaks of Borkowski, as in jalaali-js, which
agree with the official Iranian calendar for Jalali years 1178 through 1633.
Financial dates are plain dates; this module never involves time zones.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

MIN_YEAR: Final = 1178
MAX_YEAR: Final = 1633
MONTHS: Final = 12
# Farvardin to Shahrivar have 31 days, Mehr to Bahman 30, and Esfand 29 or 30.
LONG_MONTHS: Final = 6
LAST_THIRTY_DAY_MONTH: Final = 11
DAYS_IN_FIRST_HALF: Final = LONG_MONTHS * 31

# Borkowski's arithmetic: a 33-year cycle with special handling near breaks.
_CYCLE: Final = 33
_LEAP_EDGE: Final = 4
_NEAR_BREAK: Final = 6

_BREAKS: Final = (
    -61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210,
    1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178,
)


def _div(a: int, b: int) -> int:
    """Integer division truncated toward zero."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def _mod(a: int, b: int) -> int:
    return a - _div(a, b) * b


@dataclass(frozen=True, order=True)
class JalaliDate:
    year: int
    month: int
    day: int

    def __post_init__(self) -> None:
        _check_year(self.year)
        if not 1 <= self.month <= MONTHS:
            raise ValueError("Jalali month must be between 1 and 12")
        if not 1 <= self.day <= month_length(self.year, self.month):
            raise ValueError("day is outside the Jalali month")

    def isoformat(self) -> str:
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"


def _check_year(year: int) -> None:
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise ValueError(f"Jalali year must be between {MIN_YEAR} and {MAX_YEAR}")


def _year_info(jy: int) -> tuple[int, date]:
    """Return (leap offset, Gregorian date of 1 Farvardin) for a Jalali year."""
    gy = jy + 621
    leap_j = -14
    jp = _BREAKS[0]
    jump = 0
    for jm in _BREAKS[1:]:
        jump = jm - jp
        if jy < jm:
            break
        leap_j += _div(jump, 33) * 8 + _div(_mod(jump, 33), 4)
        jp = jm
    n = jy - jp
    leap_j += _div(n, 33) * 8 + _div(_mod(n, 33) + 3, 4)
    if _mod(jump, _CYCLE) == _LEAP_EDGE and jump - n == _LEAP_EDGE:
        leap_j += 1
    leap_g = _div(gy, 4) - _div((_div(gy, 100) + 1) * 3, 4) - 150
    march = 20 + leap_j - leap_g
    if jump - n < _NEAR_BREAK:
        n = n - jump + _div(jump + 4, 33) * 33
    leap = _mod(_mod(n + 1, 33) - 1, 4)
    if leap == -1:
        leap = 4
    return leap, date(gy, 3, march)


def is_leap(year: int) -> bool:
    _check_year(year)
    return _year_info(year)[0] == 0


def month_length(year: int, month: int) -> int:
    if month <= LONG_MONTHS:
        return 31
    if month <= LAST_THIRTY_DAY_MONTH:
        return 30
    return 30 if is_leap(year) else 29


def new_year(year: int) -> date:
    """Gregorian date of 1 Farvardin of the Jalali year."""
    _check_year(year)
    return _year_info(year)[1]


def to_gregorian(value: JalaliDate) -> date:
    if value.month <= LONG_MONTHS:
        month_offset = (value.month - 1) * 31
    else:
        month_offset = DAYS_IN_FIRST_HALF + (value.month - LONG_MONTHS - 1) * 30
    return new_year(value.year) + timedelta(days=month_offset + value.day - 1)


def from_gregorian(value: date) -> JalaliDate:
    year = value.year - 621
    # Dey to Esfand of MAX_YEAR fall in the Gregorian year of MAX_YEAR + 1, so
    # that year's 1 Farvardin is looked up without the supported-range check.
    if year != MAX_YEAR + 1:
        _check_year(year)
    if value < _year_info(year)[1]:
        year -= 1
    start = new_year(year)
    offset = (value - start).days
    if offset < DAYS_IN_FIRST_HALF:
        return JalaliDate(year, offset // 31 + 1, offset % 31 + 1)
    offset -= DAYS_IN_FIRST_HALF
    return JalaliDate(year, offset // 30 + LONG_MONTHS + 1, offset % 30 + 1)
