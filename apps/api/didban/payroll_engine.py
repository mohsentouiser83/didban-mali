"""Statutory payroll calculation engine for Iranian labor, social security, and direct taxation laws."""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import jdatetime

from .money_type import canonical_money


def current_jalali_year() -> int:
    """Return the current Jalali year."""
    return jdatetime.date.today().year

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")

STANDARD_MONTHLY_HOURS = Decimal("220")
STANDARD_DAILY_HOURS = Decimal("7.333333")
OVERTIME_MULTIPLIER = Decimal("1.4")  # ماده ۵۹: ۴۰٪ اضافه بر مزد هر ساعت
NIGHT_WORK_PREMIUM = Decimal("0.35")  # ماده ۵۸: ۳۵٪ اضافه بر مزد ساعت کار عادی شب
HOLIDAY_WORK_MULTIPLIER = Decimal("1.4")  # ماده ۶۲: مزد ساعت کار در تعطیل با ۴۰٪ اضافه

# ماده ۵۵ قانون کار: فوق‌العادهٔ نوبت‌کاری بر مزد مبنا
SHIFT_PREMIUM_RATES: dict[str, Decimal] = {
    "none": Decimal("0"),
    "morning_evening": Decimal("0.10"),
    "morning_evening_night": Decimal("0.15"),
    "morning_night": Decimal("0.225"),
    "evening_night": Decimal("0.225"),
}

_NON_NEGATIVE_TIMESHEET_FIELDS = (
    "work_days",
    "work_hours",
    "overtime_hours",
    "night_work_hours",
    "holiday_work_hours",
    "absence_days",
    "absence_hours",
    "advance_payment",
    "loan_installment",
    "other_deductions",
    "bonus_amount",
)

# Social security structural defaults
EMPLOYEE_INSURANCE_RATE_NORMAL = Decimal("0.07")
EMPLOYER_INSURANCE_RATE_NORMAL = Decimal("0.23")  # 20% + 3% بیکاری
EMPLOYER_INSURANCE_RATE_NO_UNEMPLOYMENT = Decimal("0.20")  # بدون ۳٪ بیکاری (اتباع و بازنشستگان)
INSURANCE_CEILING_MULTIPLIER = Decimal("7")  # سقف حقوق مشمول بیمه = ۷ برابر حداقل دستمزد


def _neutral_rate_defaults() -> dict[str, Any]:
    """Return zero-allowance structural defaults when no verified rate set exists.

    Never falls back silently to a previous year's statutory figures.
    """
    return {
        "daily_min_wage": ZERO,
        "monthly_grocery_allowance": ZERO,
        "monthly_housing_allowance": ZERO,
        "monthly_marital_allowance": ZERO,
        "monthly_child_allowance_per_child": ZERO,
        "daily_tenure_base": ZERO,
        "insurance_ceiling_multiplier": INSURANCE_CEILING_MULTIPLIER,
        "insurance_ceiling": ZERO,
        "standard_monthly_hours": STANDARD_MONTHLY_HOURS,
        "overtime_multiplier": OVERTIME_MULTIPLIER,
        "night_work_premium": NIGHT_WORK_PREMIUM,
        "holiday_work_multiplier": HOLIDAY_WORK_MULTIPLIER,
        "tax_exempt_threshold_monthly": ZERO,
        "tax_brackets_monthly": (),
        "employee_insurance_rate": EMPLOYEE_INSURANCE_RATE_NORMAL,
        "employer_insurance_rate": EMPLOYER_INSURANCE_RATE_NORMAL,
        "employer_insurance_rate_no_unemployment": EMPLOYER_INSURANCE_RATE_NO_UNEMPLOYMENT,
    }


def _normalize_tax_brackets(raw_brackets: Any) -> tuple[tuple[Decimal, Decimal, Decimal], ...]:
    if not raw_brackets:
        return ()
    normalized: list[tuple[Decimal, Decimal, Decimal]] = []
    for item in raw_brackets:
        if isinstance(item, dict):
            normalized.append(
                (Decimal(str(item["lower"])), Decimal(str(item["upper"])), Decimal(str(item["rate"])))
            )
        else:
            lo, hi, rate = item
            normalized.append((Decimal(str(lo)), Decimal(str(hi)), Decimal(str(rate))))
    return tuple(normalized)


def rate_set_to_engine_dict(rate_set: dict[str, Any]) -> dict[str, Any]:
    """Convert a PayrollRateSet dict/snapshot into Decimal engine parameters."""
    emp_share = Decimal(str(rate_set.get("employee_insurance_rate", EMPLOYEE_INSURANCE_RATE_NORMAL)))
    if "unemployment_insurance_rate" in rate_set and rate_set["unemployment_insurance_rate"] is not None:
        empr_base = Decimal(str(rate_set.get("employer_insurance_rate", EMPLOYER_INSURANCE_RATE_NO_UNEMPLOYMENT)))
        unemp = Decimal(str(rate_set["unemployment_insurance_rate"]))
        empr_total = empr_base + unemp
        empr_no_unemp = empr_base
    else:
        empr_total = Decimal(str(rate_set.get("employer_insurance_rate", EMPLOYER_INSURANCE_RATE_NORMAL)))
        empr_no_unemp = Decimal(
            str(rate_set.get("employer_insurance_rate_no_unemployment", EMPLOYER_INSURANCE_RATE_NO_UNEMPLOYMENT))
        )

    return {
        "daily_min_wage": Decimal(str(rate_set.get("daily_min_wage", "0"))),
        "monthly_grocery_allowance": Decimal(str(rate_set.get("monthly_grocery_allowance", "0"))),
        "monthly_housing_allowance": Decimal(str(rate_set.get("monthly_housing_allowance", "0"))),
        "monthly_marital_allowance": Decimal(str(rate_set.get("monthly_marital_allowance", "0"))),
        "monthly_child_allowance_per_child": Decimal(str(rate_set.get("monthly_child_allowance_per_child", "0"))),
        "daily_tenure_base": Decimal(str(rate_set.get("daily_tenure_base", "0"))),
        "insurance_ceiling_multiplier": Decimal(
            str(rate_set.get("insurance_ceiling_multiplier", INSURANCE_CEILING_MULTIPLIER))
        ),
        "insurance_ceiling": Decimal(str(rate_set.get("insurance_ceiling", "0"))),
        "standard_monthly_hours": Decimal(str(rate_set.get("standard_monthly_hours", STANDARD_MONTHLY_HOURS))),
        "overtime_multiplier": Decimal(str(rate_set.get("overtime_multiplier", OVERTIME_MULTIPLIER))),
        "night_work_premium": Decimal(str(rate_set.get("night_work_premium") or NIGHT_WORK_PREMIUM)),
        "holiday_work_multiplier": Decimal(
            str(rate_set.get("holiday_work_multiplier") or HOLIDAY_WORK_MULTIPLIER)
        ),
        "tax_exempt_threshold_monthly": Decimal(str(rate_set.get("tax_exempt_threshold_monthly", "0"))),
        "tax_brackets_monthly": _normalize_tax_brackets(rate_set.get("tax_brackets_monthly")),
        "employee_insurance_rate": emp_share,
        "employer_insurance_rate": empr_total,
        "employer_insurance_rate_no_unemployment": empr_no_unemp,
    }


def resolve_payroll_rates(
    year: int | None = None,
    custom_rates: dict[str, Any] | None = None,
    rate_set: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], int | None, str]:
    """Resolve payroll rate table from a database rate set or custom company override.

    Does not silently fall back to a previous year's statutory table.
    """
    if custom_rates:
        base = rate_set_to_engine_dict(rate_set) if rate_set else _neutral_rate_defaults()
        for key, value in custom_rates.items():
            if value is not None and key in base:
                if key == "tax_brackets_monthly":
                    base[key] = _normalize_tax_brackets(value)
                else:
                    base[key] = Decimal(str(value))
        return base, year, "company_configured"
    if rate_set is not None:
        rates = rate_set_to_engine_dict(rate_set)
        rs_year = rate_set.get("jalali_year") or year
        if rate_set.get("status") == "verified":
            return rates, rs_year, f"verified_{rs_year}"
        return rates, rs_year, "unverified_period_rates"
    return _neutral_rate_defaults(), None, "unverified_period_rates"


def d(val: Any) -> Decimal:
    """Safe Decimal conversion."""
    if val is None or val == "":
        return ZERO
    return Decimal(str(val))


def round_irr(val: Decimal) -> Decimal:
    """Rounds to nearest whole Rial."""
    return val.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def calculate_slip(
    employee: dict[str, Any],
    contract: dict[str, Any] | None,
    timesheet: dict[str, Any],
    days_in_month: int = 30,
    year: int | None = None,
    custom_rates: dict[str, Any] | None = None,
    rate_set: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Calculates an employee's detailed monthly payslip using statutory rules and special conditions.

    Args:
        employee: Employee profile with exemption flags:
            - is_veteran_or_child: Art. 56 (100% tax exempt, 0% employee insurance)
            - is_foreign_national: No unemployment insurance (employer = 20%)
            - is_science_park_staff: Knowledge-based / Science park (tax exempt)
            - has_disability_charge: Severe disability dependent (50% tax exempt)
            - is_underdeveloped_region: Underdeveloped area (50% tax discount)
            - is_retired: Employed retiree (employer = 20%)
            - marital_status: 'single' or 'married'
            - children_count: int
        contract: Employment terms:
            - contract_type: 'full_time', 'part_time', 'hourly', 'project'
            - base_salary: Monthly base salary
            - daily_rate: Daily or hourly wage
            - housing_allowance: Monthly housing allowance
            - grocery_allowance: Monthly grocery allowance
            - marital_allowance: Monthly marital allowance
            - child_allowance: Monthly child allowance (or 0 for statutory)
            - tenure_allowance: Monthly tenure allowance
            - custom_fixed_allowances: Other fixed allowances
            - is_insured: bool
            - is_taxable: bool
        timesheet: Working hours and deductions for the period:
            - work_days: Number of days worked (default 30)
            - work_hours: Working hours for part-time/hourly
            - overtime_hours: Hours of overtime
            - advance_payment: Advance salary deducted
            - loan_installment: Loan installment deducted
            - other_deductions: Other deductions
            - bonus_amount: Discretionary bonus
            - absence_days: Unpaid absence days (used only when work_days is omitted)
            - absence_hours: Hourly absence deducted at the hourly wage
            - night_work_hours: Normal hours worked at night (35% premium)
            - holiday_work_hours: Hours worked on holidays (hourly wage x 1.4)
            - shift_type: none, morning_evening, morning_evening_night, morning_night, evening_night
        days_in_month: Calendar days in the payroll month (29, 30, or 31).
    """
    resolved_year = year if year is not None else current_jalali_year()
    rates, rate_table_year, rate_status = resolve_payroll_rates(resolved_year, custom_rates, rate_set)
    applied_exemptions: dict[str, Any] = {}

    # Extract contract items
    contract_type = contract.get("contract_type", "full_time") if contract else "full_time"
    base_salary = d(contract.get("base_salary")) if contract else ZERO
    daily_rate = d(contract.get("daily_rate")) if contract else ZERO
    housing_allowance = d(contract.get("housing_allowance")) if contract else rates["monthly_housing_allowance"]
    grocery_allowance = d(contract.get("grocery_allowance")) if contract else rates["monthly_grocery_allowance"]
    marital_allowance = (
        d(contract.get("marital_allowance"))
        if contract
        else (rates["monthly_marital_allowance"] if employee.get("marital_status") == "married" else ZERO)
    )
    custom_fixed = d(contract.get("custom_fixed_allowances")) if contract else ZERO
    is_insured = contract.get("is_insured", True) if contract else True
    is_taxable = contract.get("is_taxable", True) if contract else True

    # Child allowance calculation
    children_count = int(employee.get("children_count") or 0)
    contract_child_allowance = d(contract.get("child_allowance")) if contract else ZERO
    if contract_child_allowance > ZERO:
        total_child_allowance = contract_child_allowance
    else:
        total_child_allowance = rates["monthly_child_allowance_per_child"] * Decimal(children_count)

    # Tenure allowance
    tenure_allowance = d(contract.get("tenure_allowance")) if contract else ZERO

    # Timesheet values (quantities and amounts must never be negative)
    for field_name in _NON_NEGATIVE_TIMESHEET_FIELDS:
        if d(timesheet.get(field_name)) < ZERO:
            raise ValueError(f"timesheet field '{field_name}' must not be negative")
    absence_days = d(timesheet.get("absence_days", 0))
    explicit_work_days = timesheet.get("work_days")
    if explicit_work_days is None or explicit_work_days == "":
        work_days = max(ZERO, Decimal(days_in_month) - absence_days)
        if absence_days > ZERO:
            applied_exemptions["absence_days"] = str(absence_days)
    else:
        work_days = d(explicit_work_days)
    if contract_type in ("full_time", "part_time") and work_days > Decimal(days_in_month):
        applied_exemptions["work_days_capped_to_month"] = str(work_days)
        work_days = Decimal(days_in_month)
    work_hours = d(timesheet.get("work_hours", 0))
    overtime_hours = d(timesheet.get("overtime_hours", 0))
    night_work_hours = d(timesheet.get("night_work_hours", 0))
    holiday_work_hours = d(timesheet.get("holiday_work_hours", 0))
    absence_hours = d(timesheet.get("absence_hours", 0))
    advance_payment = d(timesheet.get("advance_payment", 0))
    loan_installment = d(timesheet.get("loan_installment", 0))
    other_deductions = d(timesheet.get("other_deductions", 0))
    bonus_amount = d(timesheet.get("bonus_amount", 0))
    arrears_amount = d(timesheet.get("arrears_amount", 0))
    shift_type = (timesheet.get("shift_type") or (contract.get("shift_type") if contract else None) or "none")
    if shift_type not in SHIFT_PREMIUM_RATES:
        raise ValueError(f"unknown shift_type '{shift_type}'")

    # Calculate earnings based on contract type
    standard_monthly_hours = rates["standard_monthly_hours"]
    if contract_type == "part_time":
        ratio = (
            min(ONE, work_hours / standard_monthly_hours)
            if work_hours > ZERO
            else (work_days / Decimal(days_in_month))
        )
        applied_exemptions["contract_type"] = "part_time"
        applied_exemptions["part_time_ratio"] = str(ratio)

        base_pay = round_irr(base_salary * ratio) if base_salary > ZERO else round_irr(daily_rate * work_days)
        housing_pay = round_irr(housing_allowance * ratio)
        grocery_pay = round_irr(grocery_allowance * ratio)
        marital_pay = round_irr(marital_allowance * ratio)
        child_pay = round_irr(total_child_allowance * ratio)
        tenure_pay = round_irr(tenure_allowance * ratio)
        custom_pay = round_irr(custom_fixed * ratio)
    elif contract_type == "hourly":
        applied_exemptions["contract_type"] = "hourly"
        base_pay = round_irr(daily_rate * work_hours)
        ratio = min(ONE, work_hours / standard_monthly_hours)
        housing_pay = round_irr(housing_allowance * ratio)
        grocery_pay = round_irr(grocery_allowance * ratio)
        marital_pay = round_irr(marital_allowance * ratio)
        child_pay = round_irr(total_child_allowance * ratio)
        tenure_pay = round_irr(tenure_allowance * ratio)
        custom_pay = round_irr(custom_fixed * ratio)
    elif contract_type == "project":
        applied_exemptions["contract_type"] = "project"
        base_pay = base_salary
        housing_pay = ZERO
        grocery_pay = ZERO
        marital_pay = ZERO
        child_pay = ZERO
        tenure_pay = ZERO
        custom_pay = custom_fixed
    elif contract_type == "honorarium":
        applied_exemptions["contract_type"] = "honorarium"
        base_pay = base_salary if base_salary > ZERO else (daily_rate * work_days if work_days > ZERO else ZERO)
        housing_pay = ZERO
        grocery_pay = ZERO
        marital_pay = ZERO
        child_pay = ZERO
        tenure_pay = ZERO
        custom_pay = custom_fixed
    else:  # full_time
        applied_exemptions["contract_type"] = "full_time"
        day_ratio = work_days / Decimal(days_in_month) if days_in_month > 0 else ONE
        base_pay = (
            round_irr(base_salary * day_ratio) if base_salary > ZERO else round_irr(daily_rate * work_days)
        )
        housing_pay = round_irr(housing_allowance * day_ratio)
        grocery_pay = round_irr(grocery_allowance * day_ratio)
        marital_pay = round_irr(marital_allowance * day_ratio)
        child_pay = round_irr(total_child_allowance * day_ratio)
        tenure_pay = round_irr(tenure_allowance * day_ratio)
        custom_pay = round_irr(custom_fixed * day_ratio)

    # Hourly wage for overtime, night work, holiday work and hourly absence.
    # Hourly contracts store the hourly wage in daily_rate; daily contracts convert
    # the daily wage using the standard monthly hours over 30 days.
    if contract_type == "hourly":
        hourly_wage = daily_rate
    elif contract_type in ("project", "honorarium"):
        hourly_wage = ZERO
    elif base_salary > ZERO:
        hourly_wage = base_salary / standard_monthly_hours
    elif daily_rate > ZERO:
        hourly_wage = daily_rate * Decimal("30") / standard_monthly_hours
    else:
        hourly_wage = ZERO

    overtime_pay = round_irr(overtime_hours * hourly_wage * rates["overtime_multiplier"])
    night_work_pay = round_irr(night_work_hours * hourly_wage * rates["night_work_premium"])
    holiday_work_pay = round_irr(holiday_work_hours * hourly_wage * rates["holiday_work_multiplier"])
    shift_rate = SHIFT_PREMIUM_RATES[shift_type] if contract_type in ("full_time", "part_time", "hourly") else ZERO
    shift_pay = round_irr(base_pay * shift_rate)
    if shift_rate > ZERO:
        applied_exemptions["shift_type"] = shift_type

    # Hourly absence reduces base pay only; it can never make earnings negative.
    if contract_type == "hourly" or hourly_wage == ZERO:
        absence_deduction = ZERO
    else:
        absence_deduction = min(round_irr(absence_hours * hourly_wage), base_pay)

    # Gross pay
    gross_pay = (
        base_pay
        + housing_pay
        + grocery_pay
        + marital_pay
        + child_pay
        + tenure_pay
        + custom_pay
        + overtime_pay
        + night_work_pay
        + holiday_work_pay
        + shift_pay
        + bonus_amount
        + arrears_amount
        - absence_deduction
    )

    # Social Security Insurance
    # Under labor law, child allowance is exempt from social security insurance
    if contract_type == "honorarium":
        insured_earnings = gross_pay
        employee_insurance = ZERO
        employer_insurance = round_irr(gross_pay * Decimal("0.1667"))
        applied_exemptions["honorarium_article_38_insurance"] = "16.67%"
    elif is_insured:
        raw_insured_earnings = max(ZERO, gross_pay - child_pay)
        effective_days = work_days if work_days > ZERO else Decimal(days_in_month)
        multiplier = rates.get("insurance_ceiling_multiplier", INSURANCE_CEILING_MULTIPLIER)
        explicit_ceiling = rates.get("insurance_ceiling", ZERO)
        computed_ceiling = rates["daily_min_wage"] * multiplier * Decimal("30")
        if explicit_ceiling > ZERO and (rates["daily_min_wage"] == ZERO or explicit_ceiling != computed_ceiling):
            insurance_ceiling = round_irr(explicit_ceiling / Decimal("30") * effective_days)
        else:
            insurance_ceiling = round_irr(rates["daily_min_wage"] * multiplier * effective_days)
        if raw_insured_earnings > insurance_ceiling > ZERO:
            insured_earnings = insurance_ceiling
            applied_exemptions["insurance_ceiling_applied"] = True
            applied_exemptions["insurance_ceiling"] = canonical_money(insurance_ceiling)
        else:
            insured_earnings = raw_insured_earnings

        # Employee share (7%): exempt if veteran/child under Art. 56
        if employee.get("is_veteran_or_child"):
            employee_insurance = ZERO
            applied_exemptions["veteran_employee_insurance_exempt"] = True
        else:
            employee_insurance = round_irr(insured_earnings * rates["employee_insurance_rate"])

        # Employer share (23% normal, 20% for foreign nationals or retirees without 3% unemployment)
        if employee.get("is_foreign_national") or employee.get("is_retired"):
            employer_rate = rates["employer_insurance_rate_no_unemployment"]
            if employee.get("is_foreign_national"):
                applied_exemptions["foreign_national_no_unemployment_insurance"] = True
            if employee.get("is_retired"):
                applied_exemptions["retired_no_unemployment_insurance"] = True
        else:
            employer_rate = rates["employer_insurance_rate"]

        employer_insurance = round_irr(insured_earnings * employer_rate)
    else:
        insured_earnings = ZERO
        employee_insurance = ZERO
        employer_insurance = ZERO

    # Payroll Tax calculation
    if contract_type == "honorarium":
        taxable_earnings = gross_pay
        payroll_tax = round_irr(gross_pay * Decimal("0.10"))
        applied_exemptions["honorarium_article_86_flat_tax"] = "10%"
    elif is_taxable:
        # Check complete tax exemptions:
        # 1. Veteran / child of martyr/veteran (Art. 56)
        # 2. Science park / knowledge-based staff (Art. 10 / Art. 91)
        if employee.get("is_veteran_or_child"):
            taxable_earnings = ZERO
            payroll_tax = ZERO
            applied_exemptions["art_56_veteran_tax_exempt"] = True
        elif employee.get("is_science_park_staff"):
            taxable_earnings = ZERO
            payroll_tax = ZERO
            applied_exemptions["science_park_tax_exempt"] = True
        else:
            # Statutory deduction: 2/7 of employee insurance is tax deductible (Art. 137)
            exempt_insurance_portion = round_irr(employee_insurance * Decimal("2") / Decimal("7"))
            taxable_earnings = max(ZERO, gross_pay - exempt_insurance_portion)

            # Severe disability guardian exemption (Art. 25: 50% exempt)
            if employee.get("has_disability_charge"):
                taxable_earnings = round_irr(taxable_earnings * Decimal("0.50"))
                applied_exemptions["art_25_disability_charge_50pct_exempt"] = True

            # Calculate progressive tax using monthly brackets
            computed_tax = ZERO
            if taxable_earnings > rates["tax_exempt_threshold_monthly"]:
                for lower, upper, rate in rates["tax_brackets_monthly"]:
                    if taxable_earnings > lower:
                        taxable_in_tier = min(taxable_earnings, upper) - lower
                        computed_tax += taxable_in_tier * rate

            # Underdeveloped area 50% discount (Art. 92)
            if employee.get("is_underdeveloped_region"):
                computed_tax = computed_tax * Decimal("0.50")
                applied_exemptions["art_92_underdeveloped_region_50pct_discount"] = True

            payroll_tax = round_irr(computed_tax)
    else:
        taxable_earnings = ZERO
        payroll_tax = ZERO

    # Total deductions & Net Pay
    total_deductions = (
        employee_insurance + payroll_tax + advance_payment + loan_installment + other_deductions
    )
    uncollected_deductions = max(ZERO, total_deductions - gross_pay)
    if uncollected_deductions > ZERO:
        applied_exemptions["deductions_exceed_gross"] = True
    net_pay = max(ZERO, gross_pay - total_deductions)
    continuous_earnings = (
        base_pay + housing_pay + grocery_pay + marital_pay + child_pay + tenure_pay + custom_pay + shift_pay
    )
    non_continuous_earnings = overtime_pay + night_work_pay + holiday_work_pay + bonus_amount + arrears_amount

    return {
        "base_pay": canonical_money(base_pay),
        "housing_pay": canonical_money(housing_pay),
        "grocery_pay": canonical_money(grocery_pay),
        "marital_pay": canonical_money(marital_pay),
        "child_pay": canonical_money(child_pay),
        "tenure_pay": canonical_money(tenure_pay),
        "custom_pay": canonical_money(custom_pay),
        "overtime_pay": canonical_money(overtime_pay),
        "night_work_pay": canonical_money(night_work_pay),
        "holiday_work_pay": canonical_money(holiday_work_pay),
        "shift_pay": canonical_money(shift_pay),
        "absence_deduction": canonical_money(absence_deduction),
        "hourly_wage": canonical_money(round_irr(hourly_wage)),
        "bonus_amount": canonical_money(bonus_amount),
        "arrears_amount": canonical_money(arrears_amount),
        "continuous_earnings": canonical_money(continuous_earnings),
        "non_continuous_earnings": canonical_money(non_continuous_earnings),
        "gross_pay": canonical_money(gross_pay),
        "insured_earnings": canonical_money(insured_earnings),
        "taxable_earnings": canonical_money(taxable_earnings),
        "employee_insurance": canonical_money(employee_insurance),
        "employer_insurance": canonical_money(employer_insurance),
        "payroll_tax": canonical_money(payroll_tax),
        "advance_payment": canonical_money(advance_payment),
        "loan_installment": canonical_money(loan_installment),
        "other_deductions": canonical_money(other_deductions),
        "total_deductions": canonical_money(total_deductions),
        "net_pay": canonical_money(net_pay),
        "uncollected_deductions": canonical_money(uncollected_deductions),
        "applied_exemptions": applied_exemptions,
        "rate_table_year": rate_table_year,
        "rate_status": rate_status,
    }


def calculate_end_of_service(
    base_salary: Decimal,
    hire_date: Any,
    calculation_date: Any,
    used_leave_days: Decimal = ZERO,
    total_days_worked_override: int | None = None,
    year: int | None = None,
    rate_set: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Calculates statutory Eydi (عیدی), Sanavat (حق سنوات), and leave settlement (تسویه مانده مرخصی).

    Statutory rules:
    - Eydi: 60 days of base salary per full year, capped between 2x and 3x monthly minimum wage.
    - Sanavat: 1 month base salary for each full year of service (pro-rated for partial years).
    - Leave: 30 days per year (2.5 days/month). Unused days redeemed at daily base rate.
    """
    salary = max(ZERO, d(base_salary))

    if total_days_worked_override is not None and total_days_worked_override >= 0:
        days_worked = total_days_worked_override
    elif hire_date and calculation_date:
        # Date difference
        delta = (calculation_date - hire_date).days + 1
        days_worked = max(0, delta)
    else:
        days_worked = 365

    years_worked = (Decimal(days_worked) / Decimal("365")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    # Settlement Jalali year and its Gregorian window. Eydi and leave accrue only
    # for days worked inside this year, not for the whole service period.
    if year is not None:
        eos_year = year
    elif calculation_date is not None:
        eos_year = jdatetime.date.fromgregorian(date=calculation_date).year
    else:
        eos_year = current_jalali_year()
    year_start = jdatetime.date(eos_year, 1, 1).togregorian()
    next_year_start = jdatetime.date(eos_year + 1, 1, 1).togregorian()
    year_length = (next_year_start - year_start).days

    if total_days_worked_override is None and hire_date and calculation_date:
        period_start = max(hire_date, year_start)
        period_end = min(calculation_date, next_year_start - timedelta(days=1))
        days_worked_in_year = max(0, (period_end - period_start).days + 1)
    else:
        days_worked_in_year = min(year_length, days_worked)

    # 1. Eydi calculation
    eos_rates, _, _ = resolve_payroll_rates(eos_year, rate_set=rate_set)
    min_wage_monthly = eos_rates["daily_min_wage"] * Decimal("30")
    eydi_floor = Decimal("2") * min_wage_monthly
    eydi_ceiling = Decimal("3") * min_wage_monthly
    full_year_eydi = min(max(Decimal("2") * salary, eydi_floor), eydi_ceiling)
    eydi_amount = round_irr(full_year_eydi * Decimal(days_worked_in_year) / Decimal(year_length))

    # 2. Sanavat calculation (Article 24 Labor Law)
    sanavat_amount = round_irr(salary * Decimal(days_worked) / Decimal("365"))

    # 3. Leave calculation & settlement (Article 64 / 66 Labor Law)
    accrued_leave_days = (Decimal(days_worked_in_year) / Decimal(year_length) * Decimal("30")).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    remaining_leave_days = max(ZERO, accrued_leave_days - d(used_leave_days))
    daily_wage = round_irr(salary / Decimal("30")) if salary > ZERO else ZERO
    leave_settlement_amount = round_irr(remaining_leave_days * daily_wage)

    total_settlement = eydi_amount + sanavat_amount + leave_settlement_amount

    return {
        "days_worked": days_worked,
        "years_worked": str(years_worked),
        "days_worked_in_year": days_worked_in_year,
        "base_salary": canonical_money(salary),
        "daily_wage": canonical_money(daily_wage),
        "eydi_amount": canonical_money(eydi_amount),
        "eydi_ceiling": canonical_money(eydi_ceiling),
        "eydi_floor": canonical_money(eydi_floor),
        "sanavat_amount": canonical_money(sanavat_amount),
        "accrued_leave_days": str(accrued_leave_days),
        "used_leave_days": str(used_leave_days),
        "remaining_leave_days": str(remaining_leave_days),
        "leave_settlement_amount": canonical_money(leave_settlement_amount),
        "total_settlement": canonical_money(total_settlement),
    }


def calculate_reverse_payroll(
    target_amount: Any,
    target_mode: str = "net",
    decomposition_mode: str = "custom_allowances",
    employee: dict[str, Any] | None = None,
    contract_overrides: dict[str, Any] | None = None,
    timesheet: dict[str, Any] | None = None,
    days_in_month: int = 30,
    year: int | None = None,
    custom_rates: dict[str, Any] | None = None,
    rate_set: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reverse-calculate contract salary items from a target net or gross monthly amount.

    Args:
        target_amount: Desired monthly net or gross pay in IRR.
        target_mode: 'net' (خالص دریافتی) or 'gross' (ناخالص).
        decomposition_mode:
            - 'custom_allowances': Keep statutory minimum base salary and place remainder in custom_fixed_allowances.
            - 'base_salary': Keep statutory allowances fixed and solve for base_salary.
        employee: Employee profile dict (marital_status, children_count, exemption flags).
        contract_overrides: Optional fixed overrides (contract_type, is_insured, is_taxable,
            housing_allowance, grocery_allowance, marital_allowance, child_allowance, tenure_allowance).
        timesheet: Optional timesheet dict (work_days, work_hours, overtime_hours, advance_payment,
            loan_installment, other_deductions, bonus_amount).
        days_in_month: Calendar days in the month (29, 30, or 31).
        year: Jalali year for rate table lookup.
        custom_rates: Optional company-level rate overrides.
    """
    emp = dict(employee or {})
    overrides = dict(contract_overrides or {})
    ts = dict(timesheet or {})
    if "work_days" not in ts or ts["work_days"] is None:
        ts["work_days"] = days_in_month

    resolved_year = year if year is not None else current_jalali_year()
    rates, rate_table_year, rate_status = resolve_payroll_rates(resolved_year, custom_rates, rate_set)
    target = round_irr(max(ZERO, d(target_amount)))
    contract_type = overrides.get("contract_type", "full_time")
    is_insured = overrides.get("is_insured", True)
    is_taxable = overrides.get("is_taxable", True)

    children_count = int(emp.get("children_count") or 0)
    is_married = emp.get("marital_status") == "married"

    def _opt_allowance(key: str, default_val: Decimal) -> Decimal:
        val = overrides.get(key)
        if val is None or val == "":
            return default_val
        return max(ZERO, d(val))

    if contract_type in ("project", "honorarium"):
        housing_allowance = _opt_allowance("housing_allowance", ZERO)
        grocery_allowance = _opt_allowance("grocery_allowance", ZERO)
        marital_allowance = _opt_allowance("marital_allowance", ZERO)
        child_allowance = _opt_allowance("child_allowance", ZERO)
        tenure_allowance = _opt_allowance("tenure_allowance", ZERO)
        min_monthly_base = ZERO
    else:
        housing_allowance = _opt_allowance("housing_allowance", rates["monthly_housing_allowance"])
        grocery_allowance = _opt_allowance("grocery_allowance", rates["monthly_grocery_allowance"])
        marital_allowance = _opt_allowance(
            "marital_allowance",
            rates["monthly_marital_allowance"] if is_married else ZERO,
        )
        child_allowance = _opt_allowance(
            "child_allowance",
            rates["monthly_child_allowance_per_child"] * Decimal(children_count),
        )
        tenure_allowance = _opt_allowance("tenure_allowance", ZERO)
        min_monthly_base = rates["daily_min_wage"] * Decimal(days_in_month)

    def _eval(unknown_val: Decimal, force_base_only: bool = False) -> tuple[dict[str, Any], dict[str, Any]]:
        if force_base_only or decomposition_mode == "base_salary":
            base_salary = unknown_val
            custom_fixed = _opt_allowance("custom_fixed_allowances", ZERO)
        else:
            base_salary = min_monthly_base
            custom_fixed = unknown_val

        contract_dict: dict[str, Any] = {
            "contract_type": contract_type,
            "base_salary": str(base_salary),
            "daily_rate": str(round_irr(base_salary / Decimal(days_in_month)) if days_in_month > 0 else ZERO),
            "housing_allowance": str(housing_allowance),
            "grocery_allowance": str(grocery_allowance),
            "marital_allowance": str(marital_allowance),
            "child_allowance": str(child_allowance),
            "tenure_allowance": str(tenure_allowance),
            "custom_fixed_allowances": str(custom_fixed),
            "is_insured": is_insured,
            "is_taxable": is_taxable,
        }
        slip = calculate_slip(
            emp,
            contract_dict,
            ts,
            days_in_month=days_in_month,
            year=resolved_year,
            custom_rates=custom_rates,
            rate_set=rate_set,
        )
        return contract_dict, slip

    metric_key = "net_pay" if target_mode == "net" else "gross_pay"

    # Baseline at unknown_val = 0
    _, baseline_slip = _eval(ZERO)
    baseline_metric = d(baseline_slip[metric_key])
    below_statutory_minimum = False
    force_base_only = False

    if target < baseline_metric:
        # Target is lower than statutory minimums; fall back to scaling base_salary with zero custom allowances
        below_statutory_minimum = True
        if decomposition_mode == "custom_allowances":
            force_base_only = True
            _, base0_slip = _eval(ZERO, force_base_only=True)
            if target < d(base0_slip[metric_key]):
                # Even with base_salary = 0, statutory allowances exceed target
                best_x = ZERO
                best_contract, best_slip = _eval(ZERO, force_base_only=True)
            else:
                best_x = None
        else:
            best_x = ZERO
            best_contract, best_slip = _eval(ZERO, force_base_only=True)
    else:
        best_x = None

    if best_x is None:
        lo = ZERO
        hi = max(target * Decimal("3"), Decimal("10000000000"))
        while d(_eval(hi, force_base_only=force_base_only)[1][metric_key]) < target:
            hi *= Decimal("2")
            if hi > Decimal("100000000000000"):
                break

        lo_int = int(lo)
        hi_int = int(hi)
        while lo_int < hi_int:
            mid = (lo_int + hi_int) // 2
            _, mid_slip = _eval(Decimal(mid), force_base_only=force_base_only)
            if d(mid_slip[metric_key]) < target:
                lo_int = mid + 1
            else:
                hi_int = mid

        # Pick closest between lo_int - 1, lo_int, lo_int + 1 to minimize rounding discrepancy
        candidates = [Decimal(c) for c in (lo_int - 1, lo_int, lo_int + 1) if c >= 0]
        best_diff = None
        best_contract = {}
        best_slip = {}
        for cand in candidates:
            c_dict, c_slip = _eval(cand, force_base_only=force_base_only)
            diff = abs(d(c_slip[metric_key]) - target)
            if best_diff is None or diff < best_diff:
                best_diff = diff
                best_contract = c_dict
                best_slip = c_slip
                if diff == ZERO:
                    break

    achieved = d(best_slip[metric_key])
    difference = achieved - target

    return {
        "target_mode": target_mode,
        "target_amount": canonical_money(target),
        "achieved_amount": canonical_money(achieved),
        "difference": canonical_money(difference),
        "exact_match": difference == ZERO,
        "decomposition_mode": decomposition_mode,
        "below_statutory_minimum": below_statutory_minimum,
        "rate_table_year": rate_table_year,
        "rate_status": rate_status,
        "contract_items": {
            "contract_type": best_contract["contract_type"],
            "base_salary": canonical_money(best_contract["base_salary"]),
            "daily_rate": canonical_money(best_contract["daily_rate"]),
            "housing_allowance": canonical_money(best_contract["housing_allowance"]),
            "grocery_allowance": canonical_money(best_contract["grocery_allowance"]),
            "marital_allowance": canonical_money(best_contract["marital_allowance"]),
            "child_allowance": canonical_money(best_contract["child_allowance"]),
            "tenure_allowance": canonical_money(best_contract["tenure_allowance"]),
            "custom_fixed_allowances": canonical_money(best_contract["custom_fixed_allowances"]),
            "is_insured": best_contract["is_insured"],
            "is_taxable": best_contract["is_taxable"],
        },
        "slip": best_slip,
    }

