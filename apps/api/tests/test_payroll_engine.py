"""Unit tests for the statutory payroll calculation engine and legal exemptions."""

from didban.payroll_engine import calculate_slip
from didban.payroll_rate_seed import LEGACY_PAYROLL_RATE_SEEDS

SEED_1403 = {**LEGACY_PAYROLL_RATE_SEEDS[0], "status": "verified"}
SEED_1404 = {**LEGACY_PAYROLL_RATE_SEEDS[1], "status": "verified"}
SEED_1405 = {**LEGACY_PAYROLL_RATE_SEEDS[2], "status": "verified"}
MONTHLY_HOUSING_ALLOWANCE_1403 = SEED_1403["monthly_housing_allowance"]
MONTHLY_GROCERY_ALLOWANCE_1403 = SEED_1403["monthly_grocery_allowance"]


def test_standard_fulltime_calculation():
    """Standard full-time employee below tax threshold."""
    emp = {"marital_status": "single", "children_count": 0}
    contract = {
        "contract_type": "full_time",
        "base_salary": "100000000",  # 10 million Toman
        "housing_allowance": str(MONTHLY_HOUSING_ALLOWANCE_1403),
        "grocery_allowance": str(MONTHLY_GROCERY_ALLOWANCE_1403),
        "marital_allowance": "0",
        "child_allowance": "0",
        "tenure_allowance": "0",
        "custom_fixed_allowances": "0",
        "is_insured": True,
        "is_taxable": True,
    }
    timesheet = {"work_days": 30, "overtime_hours": 0}
    res = calculate_slip(emp, contract, timesheet, days_in_month=30, year=1403, rate_set=SEED_1403)

    # Gross: 100M + 9M + 14M = 123,000,000 IRR
    assert res["gross_pay"] == "123000000"
    assert res["insured_earnings"] == "123000000"
    # Employee insurance: 7% of 123M = 8,610,000
    assert res["employee_insurance"] == "8610000"
    # Employer insurance: 23% of 123M = 28,290,000
    assert res["employer_insurance"] == "28290000"
    # Taxable: 123M - (2/7 * 8.61M = 2,460,000) = 120,540,000 IRR
    # Threshold is 120,000,000, excess is 540,000 at 10% = 54,000
    assert res["payroll_tax"] == "54000"
    # Net: 123M - (8.61M + 54k) = 114,336,000
    assert res["net_pay"] == "114336000"


def test_veteran_exemption_art_56():
    """Veteran / child of martyr: 100% tax exempt and 0% employee insurance."""
    emp = {
        "marital_status": "married",
        "children_count": 1,
        "is_veteran_or_child": True,
    }
    contract = {
        "contract_type": "full_time",
        "base_salary": "300000000",  # 30M Toman (high salary)
        "housing_allowance": str(MONTHLY_HOUSING_ALLOWANCE_1403),
        "grocery_allowance": str(MONTHLY_GROCERY_ALLOWANCE_1403),
        "is_insured": True,
        "is_taxable": True,
    }
    timesheet = {"work_days": 30}
    res = calculate_slip(emp, contract, timesheet, days_in_month=30, year=1403, rate_set=SEED_1403)

    # 100% tax exempt under Art. 56
    assert res["payroll_tax"] == "0"
    assert res["applied_exemptions"]["art_56_veteran_tax_exempt"] is True
    # 0% employee insurance under veteran rules
    assert res["employee_insurance"] == "0"
    assert res["applied_exemptions"]["veteran_employee_insurance_exempt"] is True
    # Employer insurance still applies (23%)
    assert int(res["employer_insurance"]) > 0


def test_foreign_national_no_unemployment_insurance():
    """Foreign nationals: exempt from 3% unemployment insurance (employer pays 20% instead of 23%)."""
    emp = {"is_foreign_national": True, "marital_status": "single", "children_count": 0}
    contract = {
        "contract_type": "full_time",
        "base_salary": "100000000",
        "housing_allowance": "0",
        "grocery_allowance": "0",
        "is_insured": True,
        "is_taxable": False,
    }
    timesheet = {"work_days": 30}
    res = calculate_slip(emp, contract, timesheet, days_in_month=30, year=1403, rate_set=SEED_1403)

    # Insured: 100M
    assert res["insured_earnings"] == "100000000"
    # Employee share: 7% = 7M
    assert res["employee_insurance"] == "7000000"
    # Employer share: 20% (not 23%) = 20M
    assert res["employer_insurance"] == "20000000"
    assert res["applied_exemptions"]["foreign_national_no_unemployment_insurance"] is True


def test_science_park_staff_exemption():
    """Science park / knowledge-based staff: zero tax rate."""
    emp = {"is_science_park_staff": True}
    contract = {
        "contract_type": "full_time",
        "base_salary": "250000000",
        "is_insured": True,
        "is_taxable": True,
    }
    timesheet = {"work_days": 30}
    res = calculate_slip(emp, contract, timesheet, days_in_month=30, year=1403, rate_set=SEED_1403)

    assert res["payroll_tax"] == "0"
    assert res["applied_exemptions"]["science_park_tax_exempt"] is True


def test_disability_guardian_and_underdeveloped_region():
    """Severe disability guardian (50% tax exempt) in underdeveloped area (50% discount)."""
    emp = {
        "has_disability_charge": True,
        "is_underdeveloped_region": True,
    }
    contract = {
        "contract_type": "full_time",
        "base_salary": "300000000",  # High income
        "housing_allowance": "0",
        "grocery_allowance": "0",
        "is_insured": False,
        "is_taxable": True,
    }
    timesheet = {"work_days": 30}
    res = calculate_slip(emp, contract, timesheet, days_in_month=30, year=1403, rate_set=SEED_1403)

    assert res["applied_exemptions"]["art_25_disability_charge_50pct_exempt"] is True
    assert res["applied_exemptions"]["art_92_underdeveloped_region_50pct_discount"] is True
    # Tax should be calculated and reduced
    assert int(res["payroll_tax"]) > 0


def test_part_time_proportionate_calculation():
    """Part-time contract: hours worked scaled to 220 standard monthly hours."""
    emp = {"marital_status": "single", "children_count": 0}
    contract = {
        "contract_type": "part_time",
        "base_salary": "220000000",
        "housing_allowance": "22000000",
        "grocery_allowance": "22000000",
        "is_insured": True,
        "is_taxable": True,
    }
    # Worked 110 hours out of 220 (50%)
    timesheet = {"work_hours": 110}
    res = calculate_slip(emp, contract, timesheet)

    assert res["applied_exemptions"]["contract_type"] == "part_time"
    # Base pay should be half (110M)
    assert res["base_pay"] == "110000000"
    assert res["housing_pay"] == "11000000"
    assert res["grocery_pay"] == "11000000"
    assert res["gross_pay"] == "132000000"


def test_configurable_year_rates_and_unverified_fallback():
    """Custom company rates override 1403 defaults; unknown years fall back to unverified_period_rates."""
    emp = {"marital_status": "single", "children_count": 0}
    contract = {
        "contract_type": "full_time",
        "base_salary": "250000000",
        "housing_allowance": "0",
        "grocery_allowance": "0",
        "is_insured": False,
        "is_taxable": True,
    }
    unverified = calculate_slip(emp, contract, {"work_days": 30}, year=1406)
    assert unverified["rate_table_year"] is None
    assert unverified["rate_status"] == "unverified_period_rates"

    configured = calculate_slip(
        emp,
        contract,
        {"work_days": 30},
        year=1404,
        custom_rates={"tax_exempt_threshold_monthly": "240000000", "tax_brackets_monthly": [(240000000, 300000000, "0.10")]},
    )
    assert configured["rate_table_year"] == 1404
    assert configured["rate_status"] == "company_configured"
    assert configured["payroll_tax"] == "1000000"


def test_reverse_payroll_net_and_gross():
    """Reverse payroll solves exact net and gross targets and decomposes into contract items."""
    from didban.payroll_engine import calculate_reverse_payroll

    # 1. Target Net Pay (300,000,000 IRR = 30M Toman) with custom_allowances mode
    res_net = calculate_reverse_payroll(
        target_amount="300000000",
        target_mode="net",
        decomposition_mode="custom_allowances",
        employee={"marital_status": "married", "children_count": 1},
        days_in_month=30,
        year=1403,
        rate_set=SEED_1403,
    )
    assert res_net["target_mode"] == "net"
    assert abs(int(res_net["difference"])) <= 1
    assert res_net["contract_items"]["base_salary"] == "71661840"
    assert res_net["contract_items"]["housing_allowance"] == "9000000"
    assert res_net["contract_items"]["grocery_allowance"] == "14000000"
    assert res_net["contract_items"]["marital_allowance"] == "5000000"
    assert res_net["contract_items"]["child_allowance"] == "7166184"
    assert int(res_net["contract_items"]["custom_fixed_allowances"]) > 0
    assert int(res_net["slip"]["employee_insurance"]) > 0
    assert int(res_net["slip"]["payroll_tax"]) > 0

    # Forward check matches reverse output
    forward = calculate_slip(
        {"marital_status": "married", "children_count": 1},
        res_net["contract_items"],
        {"work_days": 30},
        days_in_month=30,
        year=1403,
        rate_set=SEED_1403,
    )
    assert forward["net_pay"] == res_net["slip"]["net_pay"]

    # 2. Target Gross Pay (250,000,000 IRR) with base_salary mode
    res_gross = calculate_reverse_payroll(
        target_amount="250000000",
        target_mode="gross",
        decomposition_mode="base_salary",
        employee={"marital_status": "single", "children_count": 0},
        days_in_month=30,
        year=1403,
        rate_set=SEED_1403,
    )
    assert res_gross["exact_match"] is True
    assert res_gross["slip"]["gross_pay"] == "250000000"
    assert res_gross["contract_items"]["custom_fixed_allowances"] == "0"
    assert int(res_gross["contract_items"]["base_salary"]) == 250000000 - 9000000 - 14000000

    # 3. Target below statutory minimum flags below_statutory_minimum
    res_low = calculate_reverse_payroll(
        target_amount="50000000",
        target_mode="net",
        decomposition_mode="custom_allowances",
        employee={"marital_status": "single", "children_count": 0},
        days_in_month=30,
        year=1403,
        rate_set=SEED_1403,
    )
    assert res_low["below_statutory_minimum"] is True
    assert abs(int(res_low["difference"])) <= 1


def test_1404_rates_and_7x_insurance_ceiling():
    """1404 statutory rates and 7x daily minimum wage insurance ceiling are enforced."""
    emp = {"marital_status": "single", "children_count": 0}
    # Base salary 900,000,000 IRR (> 7 * 3,463,656 * 30 = 727,367,760 IRR)
    contract = {
        "contract_type": "full_time",
        "base_salary": "900000000",
        "housing_allowance": "9000000",
        "grocery_allowance": "22000000",
        "is_insured": True,
        "is_taxable": True,
    }
    res = calculate_slip(emp, contract, {"work_days": 30}, days_in_month=30, year=1404, rate_set=SEED_1404)
    assert res["rate_table_year"] == 1404
    assert res["rate_status"] == "verified_1404"
    # 7 * 3,463,656 * 30 = 727,367,760
    assert res["insured_earnings"] == "727367760"
    assert res["applied_exemptions"]["insurance_ceiling_applied"] is True
    assert res["applied_exemptions"]["insurance_ceiling"] == "727367760"
    assert int(res["payroll_tax"]) > 0


def test_1405_rates_and_tax_threshold():
    """1405 statutory rates: 400M IRR monthly tax exemption and 1405 allowances."""
    emp = {"marital_status": "single", "children_count": 0}
    contract = {
        "contract_type": "full_time",
        "base_salary": "400000000",
        "housing_allowance": "30000000",
        "grocery_allowance": "22000000",
        "is_insured": True,
        "is_taxable": True,
    }
    res = calculate_slip(emp, contract, {"work_days": 30}, days_in_month=30, year=1405, rate_set=SEED_1405)
    assert res["rate_table_year"] == 1405
    assert res["rate_status"] == "verified_1405"
    # Gross = 452M, employee_ins = 7% * 452M = 31,640,000, 2/7 exempt = 9,040,000
    # Taxable = 452,000,000 - 9,040,000 = 442,960,000 -> excess over 400M = 42,960,000 * 10% = 4,296,000
    assert res["payroll_tax"] == "4296000"


def test_tamin_dbf_zip_and_tax_zip_exports():
    """DBF ZIP contains valid dBase III DSKKAR00.DBF and DSKWOR00.DBF; Tax ZIP contains WK/WP/CSV."""
    import io
    import zipfile
    from didban.payroll_exports import build_tamin_dbf_zip, build_tax_zip

    kar = {"DSK_ID": "9036105073", "DSK_NAME": "برسام صنعت", "DSK_YY": 4, "DSK_MM": 1, "DSK_NUM": 1, "DSK_TDD": 31}
    wor = [{"DSW_ID": "9036105073", "DSW_YY": 4, "DSW_MM": 1, "DSW_FNAME": "امید", "DSW_LNAME": "ترابی", "DSW_IDD": 31}]
    dbf_zip = build_tamin_dbf_zip(kar, wor)
    with zipfile.ZipFile(io.BytesIO(dbf_zip), "r") as zf:
        names = set(zf.namelist())
        assert names == {"DSKKAR00.DBF", "DSKWOR00.DBF"}
        kar_bytes = zf.read("DSKKAR00.DBF")
        wor_bytes = zf.read("DSKWOR00.DBF")
        assert kar_bytes[0] == 0x03
        assert wor_bytes[0] == 0x03
        assert int.from_bytes(kar_bytes[4:8], "little") == 1
        assert int.from_bytes(wor_bytes[4:8], "little") == 1

    tax_zip = build_tax_zip("WK_HEADER", "WP_HEADER", "ROW,ID")
    with zipfile.ZipFile(io.BytesIO(tax_zip), "r") as zf:
        assert set(zf.namelist()) == {"WK.TXT", "WP.TXT", "TAX_PAYROLL.CSV"}


_NO_STATUTORY = {"is_insured": False, "is_taxable": False}


def test_overtime_for_daily_wage_contract():
    """Daily-wage full-time contracts get overtime from daily wage x 30 / 220."""
    contract = {"contract_type": "full_time", "base_salary": "0", "daily_rate": "3000000", **_NO_STATUTORY}
    res = calculate_slip({}, contract, {"work_days": 30, "overtime_hours": 10})
    assert res["base_pay"] == "90000000"
    # 3,000,000 x 30 / 220 = 409,090.909 per hour; x 10 x 1.4 = 5,727,272.7
    assert res["overtime_pay"] == "5727273"


def test_overtime_for_hourly_contract():
    """Hourly contracts use the hourly wage directly for overtime."""
    contract = {"contract_type": "hourly", "daily_rate": "500000", **_NO_STATUTORY}
    res = calculate_slip({}, contract, {"work_hours": 100, "overtime_hours": 5})
    assert res["base_pay"] == "50000000"
    assert res["overtime_pay"] == "3500000"


def test_absence_night_and_holiday_work():
    """Hourly absence is deducted; night (35%) and holiday (x1.4) work are added."""
    contract = {"contract_type": "full_time", "base_salary": "220000000", **_NO_STATUTORY}
    res = calculate_slip(
        {},
        contract,
        {"work_days": 30, "absence_hours": 4, "night_work_hours": 10, "holiday_work_hours": 8},
    )
    assert res["hourly_wage"] == "1000000"
    assert res["absence_deduction"] == "4000000"
    assert res["night_work_pay"] == "3500000"
    assert res["holiday_work_pay"] == "11200000"
    assert res["gross_pay"] == "230700000"


def test_absence_days_reduce_work_days_when_not_explicit():
    contract = {"contract_type": "full_time", "base_salary": "300000000", **_NO_STATUTORY}
    res = calculate_slip({}, contract, {"absence_days": 3}, days_in_month=30)
    assert res["base_pay"] == "270000000"
    assert res["applied_exemptions"]["absence_days"] == "3"


def test_work_days_capped_to_month_length():
    contract = {"contract_type": "full_time", "base_salary": "290000000", **_NO_STATUTORY}
    res = calculate_slip({}, contract, {"work_days": 30}, days_in_month=29)
    assert res["base_pay"] == "290000000"
    assert res["applied_exemptions"]["work_days_capped_to_month"] == "30"


def test_shift_premium_article_55():
    contract = {"contract_type": "full_time", "base_salary": "200000000", **_NO_STATUTORY}
    res = calculate_slip({}, contract, {"work_days": 30, "shift_type": "morning_evening_night"})
    assert res["shift_pay"] == "30000000"
    assert res["gross_pay"] == "230000000"


def test_negative_timesheet_and_unknown_shift_rejected():
    import pytest

    contract = {"contract_type": "full_time", "base_salary": "100000000", **_NO_STATUTORY}
    with pytest.raises(ValueError):
        calculate_slip({}, contract, {"overtime_hours": -1})
    with pytest.raises(ValueError):
        calculate_slip({}, contract, {"shift_type": "weekend"})


def test_deductions_exceeding_gross_are_reported():
    contract = {"contract_type": "full_time", "base_salary": "10000000", **_NO_STATUTORY}
    res = calculate_slip({}, contract, {"work_days": 30, "loan_installment": 15000000})
    assert res["net_pay"] == "0"
    assert res["uncollected_deductions"] == "5000000"
    assert res["applied_exemptions"]["deductions_exceed_gross"] is True
