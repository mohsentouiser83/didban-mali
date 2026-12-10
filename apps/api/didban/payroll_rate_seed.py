"""Initial historical payroll rate baselines for database seeding and draft import."""

from datetime import date
from decimal import Decimal
from typing import Any

# Seed baselines moved out of payroll_engine.py.
# All seeded records start in `draft` status until explicitly verified by an authorized user
# against the official decree (source_reference).
LEGACY_PAYROLL_RATE_SEEDS: tuple[dict[str, Any], ...] = (
    {
        "jalali_year": 1403,
        "effective_from": date(2024, 3, 20),  # 1403-01-01
        "daily_min_wage": "2388728",
        "monthly_grocery_allowance": "14000000",
        "monthly_housing_allowance": "9000000",
        "monthly_marital_allowance": "5000000",
        "monthly_child_allowance_per_child": str(Decimal("2388728") * Decimal("3")),
        "daily_tenure_base": "70000",
        "insurance_ceiling_multiplier": "7",
        "insurance_ceiling": str(Decimal("2388728") * Decimal("7") * Decimal("30")),
        "employee_insurance_rate": "0.07",
        "employer_insurance_rate": "0.20",
        "unemployment_insurance_rate": "0.03",
        "standard_monthly_hours": "220",
        "overtime_multiplier": "1.4",
        "tax_exempt_threshold_monthly": "120000000",
        "tax_brackets_monthly": [
            {"lower": "120000000", "upper": "165000000", "rate": "0.10"},
            {"lower": "165000000", "upper": "270000000", "rate": "0.15"},
            {"lower": "270000000", "upper": "400000000", "rate": "0.20"},
            {"lower": "400000000", "upper": "999999999999999", "rate": "0.30"},
        ],
        "source_reference": "بخشنامه مزد ۱۴۰۳ و قانون بودجه ۱۴۰۳ (پیش‌نویس انتقالی از کد - نیازمند تطبیق و تأیید)",
    },
    {
        "jalali_year": 1404,
        "effective_from": date(2025, 3, 21),  # 1404-01-01
        "daily_min_wage": "3463656",
        "monthly_grocery_allowance": "22000000",
        "monthly_housing_allowance": "9000000",
        "monthly_marital_allowance": "5000000",
        "monthly_child_allowance_per_child": str(Decimal("3463656") * Decimal("3")),
        "daily_tenure_base": "94000",
        "insurance_ceiling_multiplier": "7",
        "insurance_ceiling": str(Decimal("3463656") * Decimal("7") * Decimal("30")),
        "employee_insurance_rate": "0.07",
        "employer_insurance_rate": "0.20",
        "unemployment_insurance_rate": "0.03",
        "standard_monthly_hours": "220",
        "overtime_multiplier": "1.4",
        "tax_exempt_threshold_monthly": "240000000",
        "tax_brackets_monthly": [
            {"lower": "240000000", "upper": "300000000", "rate": "0.10"},
            {"lower": "300000000", "upper": "380000000", "rate": "0.15"},
            {"lower": "380000000", "upper": "500000000", "rate": "0.20"},
            {"lower": "500000000", "upper": "666666667", "rate": "0.25"},
            {"lower": "666666667", "upper": "999999999999999", "rate": "0.30"},
        ],
        "source_reference": "بخشنامه مزد ۱۴۰۴ و قانون بودجه ۱۴۰۴ (پیش‌نویس انتقالی از کد - نیازمند تطبیق و تأیید)",
    },
    {
        "jalali_year": 1405,
        "effective_from": date(2026, 3, 21),  # 1405-01-01
        "daily_min_wage": "5541850",
        "monthly_grocery_allowance": "22000000",
        "monthly_housing_allowance": "30000000",
        "monthly_marital_allowance": "5000000",
        "monthly_child_allowance_per_child": str(Decimal("5541850") * Decimal("3")),
        "daily_tenure_base": "166667",
        "insurance_ceiling_multiplier": "7",
        "insurance_ceiling": str(Decimal("5541850") * Decimal("7") * Decimal("30")),
        "employee_insurance_rate": "0.07",
        "employer_insurance_rate": "0.20",
        "unemployment_insurance_rate": "0.03",
        "standard_monthly_hours": "220",
        "overtime_multiplier": "1.4",
        "tax_exempt_threshold_monthly": "400000000",
        "tax_brackets_monthly": [
            {"lower": "400000000", "upper": "800000000", "rate": "0.10"},
            {"lower": "800000000", "upper": "1000000000", "rate": "0.15"},
            {"lower": "1000000000", "upper": "1200000000", "rate": "0.20"},
            {"lower": "1200000000", "upper": "1400000000", "rate": "0.25"},
            {"lower": "1400000000", "upper": "999999999999999", "rate": "0.30"},
        ],
        "source_reference": "بخشنامه مزد ۱۴۰۵ و قانون بودجه ۱۴۰۵ (پیش‌نویس انتقالی از کد - نیازمند تطبیق و تأیید)",
    },
)


def seed_company_payroll_rates(db: Any, company_id: str, user_id: str) -> None:
    """Seed initial draft payroll rate baselines for a newly created company."""
    from .payroll_models import PayrollRateSet

    for seed in LEGACY_PAYROLL_RATE_SEEDS:
        db.add(
            PayrollRateSet(
                company_id=company_id,
                jalali_year=seed["jalali_year"],
                effective_from=seed["effective_from"],
                daily_min_wage=seed["daily_min_wage"],
                monthly_grocery_allowance=seed["monthly_grocery_allowance"],
                monthly_housing_allowance=seed["monthly_housing_allowance"],
                monthly_marital_allowance=seed["monthly_marital_allowance"],
                monthly_child_allowance_per_child=seed["monthly_child_allowance_per_child"],
                daily_tenure_base=seed["daily_tenure_base"],
                insurance_ceiling_multiplier=seed["insurance_ceiling_multiplier"],
                insurance_ceiling=seed["insurance_ceiling"],
                employee_insurance_rate=seed["employee_insurance_rate"],
                employer_insurance_rate=seed["employer_insurance_rate"],
                unemployment_insurance_rate=seed["unemployment_insurance_rate"],
                standard_monthly_hours=seed["standard_monthly_hours"],
                overtime_multiplier=seed["overtime_multiplier"],
                tax_exempt_threshold_monthly=seed["tax_exempt_threshold_monthly"],
                tax_brackets_monthly=seed["tax_brackets_monthly"],
                source_reference=seed["source_reference"],
                status="draft",
                created_by=user_id,
                version=1,
            )
        )
