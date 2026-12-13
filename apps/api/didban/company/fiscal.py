"""Fiscal-year calendar under D24.

A fiscal year has twelve Jalali months starting on the first day of the
company's start month (Farvardin by default). It is named by the Jalali year in
which it ends, so with a Farvardin start the name equals the calendar year.
Boundaries are inclusive financial dates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from didban.company.jalali import MONTHS, JalaliDate, from_gregorian, to_gregorian

FARVARDIN = 1


@dataclass(frozen=True)
class FiscalYear:
    name: int
    start: date
    end: date

    def contains(self, value: date) -> bool:
        return self.start <= value <= self.end


def _check_start_month(start_month: int) -> None:
    if not FARVARDIN <= start_month <= MONTHS:
        raise ValueError("fiscal year start month must be between 1 and 12")


def _start_year(name: int, start_month: int) -> int:
    return name if start_month == FARVARDIN else name - 1


def fiscal_year(name: int, start_month: int = FARVARDIN) -> FiscalYear:
    """The fiscal year with the given name."""
    _check_start_month(start_month)
    first = _start_year(name, start_month)
    start = to_gregorian(JalaliDate(first, start_month, 1))
    next_start = to_gregorian(JalaliDate(first + 1, start_month, 1))
    return FiscalYear(name=name, start=start, end=next_start - timedelta(days=1))


def fiscal_year_of(value: date, start_month: int = FARVARDIN) -> FiscalYear:
    """The fiscal year that contains a financial date."""
    _check_start_month(start_month)
    jalali = from_gregorian(value)
    first = jalali.year if jalali.month >= start_month else jalali.year - 1
    name = first if start_month == FARVARDIN else first + 1
    return fiscal_year(name, start_month)
