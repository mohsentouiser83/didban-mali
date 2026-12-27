"""Exact, period-specific payroll calculation from one selected work source."""

from dataclasses import asdict, dataclass
from datetime import date
from fractions import Fraction

from didban.errors import InvalidInputError
from didban.payroll import accruals, personnel

BASIS_POINTS = 10_000
MIN_OVERTIME_RATE = 14_000
POLICY = "ir-payroll-v1"


@dataclass(frozen=True)
class TaxBand:
    upper_irr: str | None
    rate_bps: int


@dataclass(frozen=True)
class Rules:
    effective_from: date
    effective_through: date
    evidence: str
    employee_bps: int
    employer_bps: int
    insurance_excluded_irr: str
    insurance_cap_irr: str | None
    tax_excluded_irr: str
    tax_bands: tuple[TaxBand, ...]
    overtime_bps: int
    bonus_irr: str
    payment_due_date: date | None


def _round(value: Fraction) -> int:
    # Round once per component, after summing exact values across amendments.
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def _tax(base: int, bands: tuple[TaxBand, ...]) -> int:
    lower = 0
    total = 0
    for index, band in enumerate(bands):
        if (band.upper_irr is None) != (index == len(bands) - 1):
            raise InvalidInputError("the last tax band must be open", field_name="tax_bands")
        limit = personnel.rial(band.upper_irr, "tax_bands") if band.upper_irr is not None else None
        if limit is not None and limit <= lower:
            raise InvalidInputError("tax limits must increase", field_name="tax_bands")
        upper = min(base, limit) if limit is not None else base
        total += max(0, upper - lower) * band.rate_bps
        if limit is not None:
            lower = limit
    return _round(Fraction(total, BASIS_POINTS))


def _earnings(segment: dict, overtime_bps: int) -> dict[str, Fraction]:
    wage = int(segment["base_wage_irr"])
    basis = segment["wage_basis"]
    day = segment["wage_day_minutes"]
    benefits = segment["fixed_benefits_irr"]
    if day is None or benefits is None:
        raise InvalidInputError("complete the contractual wage terms", field_name="agreement")
    paid_minutes = segment["paid_days"] * day - segment["shortage_minutes"]
    if paid_minutes < 0:
        raise InvalidInputError("shortage exceeds paid time", field_name="shortage_minutes")
    paid_days = Fraction(paid_minutes, day)
    if basis == "hourly":
        hourly = Fraction(wage)
        base = (
            hourly
            * (
                segment["regular_minutes"]
                + segment["paid_leave_minutes"]
                + segment["paid_rest_days"] * day
            )
            / 60
        )
    elif basis == "piecework":
        if (
            segment["overtime_minutes"]
            or segment["paid_leave_minutes"]
            or segment["paid_rest_days"]
        ):
            raise InvalidInputError(
                "piecework requires a reviewed hourly rate", field_name="agreement"
            )
        base = Fraction(wage * segment["units"])
        hourly = Fraction()
    else:
        daily = Fraction(wage, 30) if basis == "monthly" else Fraction(wage)
        base = daily * paid_days
        hourly = daily * 60 / day
    return {
        "base_wage_irr": base,
        "benefits_irr": int(benefits) * paid_days / 30,
        "overtime_irr": hourly * segment["overtime_minutes"] * overtime_bps / (60 * BASIS_POINTS),
    }


def _allocate(rows: list[dict[str, Fraction]]) -> tuple[dict[str, int], list[dict[str, str]]]:
    """Allocate whole rials by cumulative rounding so every column matches the payslip."""
    running = dict.fromkeys(rows[0], Fraction())
    breakdown = []
    for row in rows:
        allocation = {}
        for key, value in row.items():
            previous = _round(running[key])
            running[key] += value
            allocation[key] = str(_round(running[key]) - previous)
        breakdown.append(allocation)
    return {key: _round(value) for key, value in running.items()}, breakdown


def earnings(
    snapshot: dict, overtime_bps: int,
) -> tuple[dict[str, int], list[dict[str, str]], list[dict[str, str]]]:
    rows = [_earnings(row, overtime_bps) for row in snapshot["segments"]]
    amounts, breakdown = _allocate(rows)
    exact = [{key: str(value) for key, value in row.items()} for row in rows]
    return amounts, breakdown, exact


def calculate(snapshot: dict, rules: Rules) -> dict:
    source = snapshot["source"]
    start, end = date.fromisoformat(source["start_date"]), date.fromisoformat(source["end_date"])
    if rules.effective_from > start or rules.effective_through < end:
        raise InvalidInputError("rates must cover the payroll month", field_name="effective_from")
    if rules.payment_due_date and rules.payment_due_date < end:
        raise InvalidInputError(
            "the payment due date precedes the accrual date", field_name="payment_due_date"
        )
    if rules.overtime_bps < MIN_OVERTIME_RATE:
        raise InvalidInputError(
            "overtime rate below the statutory minimum", field_name="overtime_bps"
        )
    amounts, breakdown, exact = earnings(snapshot, rules.overtime_bps)
    bonus = personnel.rial(rules.bonus_irr, "bonus_irr")
    gross = sum(amounts.values()) + bonus
    bases = {}
    for key in ("insurance", "tax"):
        field = f"{key}_excluded_irr"
        excluded = personnel.rial(getattr(rules, field), field)
        if excluded > gross:
            raise InvalidInputError("excluded amount exceeds gross pay", field_name=field)
        bases[key] = gross - excluded
    if rules.insurance_cap_irr is not None:
        cap = personnel.rial(rules.insurance_cap_irr, "insurance_cap_irr", positive=True)
        bases["insurance"] = min(bases["insurance"], cap)
    components = accruals.Components(
        **{key: str(value) for key, value in amounts.items()},
        bonus_irr=str(bonus),
        employee_insurance_irr=str(
            _round(Fraction(bases["insurance"] * rules.employee_bps, BASIS_POINTS))
        ),
        employer_insurance_irr=str(
            _round(Fraction(bases["insurance"] * rules.employer_bps, BASIS_POINTS))
        ),
        payroll_tax_irr=str(_tax(bases["tax"], rules.tax_bands)),
    )
    totals, _ = accruals.calculate_amounts(components)
    return {
        "policy": POLICY,
        "rules": {
            **asdict(rules),
            "effective_from": rules.effective_from.isoformat(),
            "effective_through": rules.effective_through.isoformat(),
            "payment_due_date": rules.payment_due_date.isoformat()
            if rules.payment_due_date
            else None,
            "tax_bands": [asdict(band) for band in rules.tax_bands],
        },
        "bases": {key: str(value) for key, value in bases.items()},
        "breakdown": breakdown,
        "exact_earnings": exact,
        "amounts": totals,
    }
