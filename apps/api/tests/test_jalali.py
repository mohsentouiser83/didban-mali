"""Jalali calendar conversion against known dates and a full round trip."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from didban.company.jalali import (
    JalaliDate,
    from_gregorian,
    is_leap,
    month_length,
    new_year,
    to_gregorian,
)


@pytest.mark.parametrize(
    ("jalali", "gregorian"),
    [
        (JalaliDate(1403, 1, 1), date(2024, 3, 20)),
        (JalaliDate(1403, 12, 30), date(2025, 3, 20)),
        (JalaliDate(1404, 1, 1), date(2025, 3, 21)),
        (JalaliDate(1404, 12, 29), date(2026, 3, 20)),
        (JalaliDate(1405, 1, 1), date(2026, 3, 21)),
        (JalaliDate(1405, 9, 22), date(2026, 12, 13)),
        (JalaliDate(1399, 12, 30), date(2021, 3, 20)),
        (JalaliDate(1357, 11, 22), date(1979, 2, 11)),
    ],
)
def test_known_dates(jalali: JalaliDate, gregorian: date) -> None:
    assert to_gregorian(jalali) == gregorian
    assert from_gregorian(gregorian) == jalali


def test_leap_years_and_esfand_length() -> None:
    assert [year for year in range(1395, 1411) if is_leap(year)] == [1395, 1399, 1403, 1408]
    assert month_length(1403, 12) == 30
    assert month_length(1404, 12) == 29
    assert month_length(1404, 6) == 31
    assert month_length(1404, 7) == 30


def test_round_trip_is_continuous() -> None:
    day = new_year(1390)
    previous = from_gregorian(day - timedelta(days=1))
    while day < new_year(1420):
        current = from_gregorian(day)
        assert to_gregorian(current) == day
        assert current > previous
        previous = current
        day += timedelta(days=1)


@pytest.mark.parametrize(
    ("jalali", "gregorian"),
    [
        (JalaliDate(1178, 1, 1), date(1799, 3, 21)),
        (JalaliDate(1633, 10, 10), date(2254, 12, 31)),
        (JalaliDate(1633, 10, 11), date(2255, 1, 1)),
        (JalaliDate(1633, 12, 29), date(2255, 3, 20)),
    ],
)
def test_supported_range_edges(jalali: JalaliDate, gregorian: date) -> None:
    # Dey to Esfand of the last supported year fall in the next Gregorian year.
    assert to_gregorian(jalali) == gregorian
    assert from_gregorian(gregorian) == jalali


@pytest.mark.parametrize("gregorian", [date(1799, 3, 20), date(2255, 3, 21), date(2300, 1, 1)])
def test_dates_outside_supported_range_are_rejected(gregorian: date) -> None:
    with pytest.raises(ValueError):
        from_gregorian(gregorian)


@pytest.mark.parametrize(
    ("year", "month", "day"),
    [(1404, 12, 30), (1404, 13, 1), (1404, 0, 1), (1404, 7, 31), (1177, 1, 1), (1634, 1, 1)],
)
def test_invalid_dates_are_rejected(year: int, month: int, day: int) -> None:
    with pytest.raises(ValueError):
        JalaliDate(year, month, day)
