"""Fiscal-year boundaries and names under D24."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from didban.company.fiscal import fiscal_year, fiscal_year_of
from didban.company.jalali import JalaliDate, to_gregorian

KHORDAD = 3
TIR = 4


def test_farvardin_start_matches_the_calendar_year() -> None:
    year = fiscal_year(1403)
    assert year.start == to_gregorian(JalaliDate(1403, 1, 1))
    assert year.end == to_gregorian(JalaliDate(1403, 12, 30))
    assert fiscal_year_of(date(2024, 3, 20)).name == 1403
    assert fiscal_year_of(date(2025, 3, 20)).name == 1403
    assert fiscal_year_of(date(2025, 3, 21)).name == 1404
    assert fiscal_year(1404).end == to_gregorian(JalaliDate(1404, 12, 29))


def test_other_start_is_named_by_its_ending_year() -> None:
    year = fiscal_year(1406, TIR)
    assert year.start == to_gregorian(JalaliDate(1405, TIR, 1))
    assert year.end == to_gregorian(JalaliDate(1406, KHORDAD, 31))
    assert fiscal_year_of(to_gregorian(JalaliDate(1405, TIR, 1)), TIR).name == 1406
    assert fiscal_year_of(to_gregorian(JalaliDate(1406, KHORDAD, 31)), TIR).name == 1406
    assert fiscal_year_of(to_gregorian(JalaliDate(1405, KHORDAD, 31)), TIR).name == 1405
    assert fiscal_year_of(date(2026, 12, 13), TIR).name == 1406


@pytest.mark.parametrize("start_month", range(1, 13))
def test_years_are_contiguous_and_cover_every_day(start_month: int) -> None:
    day = to_gregorian(JalaliDate(1398, 1, 1))
    last = to_gregorian(JalaliDate(1412, 1, 1))
    current = fiscal_year_of(day, start_month)
    while day < last:
        year = fiscal_year_of(day, start_month)
        assert year.contains(day)
        if year != current:
            assert year.name == current.name + 1
            assert year.start == current.end + timedelta(days=1)
            current = year
        day += timedelta(days=1)


@pytest.mark.parametrize("start_month", [0, 13])
def test_invalid_start_month_is_rejected(start_month: int) -> None:
    with pytest.raises(ValueError):
        fiscal_year(1404, start_month)
