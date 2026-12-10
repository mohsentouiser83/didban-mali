"""Pydantic schemas for employees, contracts, and monthly payroll runs."""

from datetime import date as CalendarDate
from typing import Annotated, Literal

from pydantic import Field, StrictInt, field_validator

from .accounting_schemas import StrictInput


def _empty_to_none(value):
    if isinstance(value, str) and not value.strip():
        return None
    return value


class EmployeeInput(StrictInput):
    employee_code: str | None = Field(default=None, min_length=1, max_length=50)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    identity_type: Literal["national_id", "foreign_national_id"] = "national_id"
    national_id: str | None = Field(default=None, max_length=20)
    father_name: str | None = Field(default=None, max_length=100)
    birth_date: CalendarDate | None = None
    hire_date: CalendarDate | None = None
    insurance_number: str | None = Field(default=None, max_length=50)
    phone: str | None = Field(default=None, max_length=30)
    iban: str | None = Field(default=None, max_length=34)
    bank_name: str | None = Field(default=None, max_length=100)
    account_number: str | None = Field(default=None, max_length=50)
    job_title: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    marital_status: Literal["single", "married"] = "single"
    children_count: StrictInt = Field(default=0, ge=0, le=50)
    active: bool = True

    # Special conditions
    is_veteran_or_child: bool = False
    is_foreign_national: bool = False
    is_science_park_staff: bool = False
    has_disability_charge: bool = False
    is_underdeveloped_region: bool = False
    is_retired: bool = False

    @field_validator(
        "employee_code",
        "national_id",
        "father_name",
        "birth_date",
        "hire_date",
        "insurance_number",
        "phone",
        "iban",
        "bank_name",
        "account_number",
        "job_title",
        "department",
        mode="before",
    )
    @classmethod
    def normalize_optional(cls, value):
        return _empty_to_none(value)


class UpdateEmployeeInput(StrictInput):
    employee_code: str | None = Field(default=None, min_length=1, max_length=50)
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    identity_type: Literal["national_id", "foreign_national_id"] | None = None
    national_id: str | None = Field(default=None, max_length=20)
    father_name: str | None = Field(default=None, max_length=100)
    birth_date: CalendarDate | None = None
    hire_date: CalendarDate | None = None
    insurance_number: str | None = Field(default=None, max_length=50)
    phone: str | None = Field(default=None, max_length=30)
    iban: str | None = Field(default=None, max_length=34)
    bank_name: str | None = Field(default=None, max_length=100)
    account_number: str | None = Field(default=None, max_length=50)
    job_title: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    marital_status: Literal["single", "married"] | None = None
    children_count: StrictInt | None = Field(default=None, ge=0, le=50)
    active: bool | None = None

    is_veteran_or_child: bool | None = None
    is_foreign_national: bool | None = None
    is_science_park_staff: bool | None = None
    has_disability_charge: bool | None = None
    is_underdeveloped_region: bool | None = None
    is_retired: bool | None = None

    @field_validator(
        "national_id",
        "father_name",
        "birth_date",
        "hire_date",
        "insurance_number",
        "phone",
        "iban",
        "bank_name",
        "account_number",
        "job_title",
        "department",
        mode="before",
    )
    @classmethod
    def normalize_optional(cls, value):
        return _empty_to_none(value)


class ContractInput(StrictInput):
    employee_id: str = Field(min_length=1, max_length=36)
    contract_number: str | None = Field(default=None, min_length=1, max_length=50)
    contract_type: Literal["full_time", "part_time", "hourly", "project", "honorarium"] = "full_time"
    start_date: CalendarDate
    end_date: CalendarDate | None = None
    status: Literal["draft", "active", "terminated"] = "active"

    base_salary: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    daily_rate: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    housing_allowance: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    grocery_allowance: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    marital_allowance: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    child_allowance: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    tenure_allowance: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    custom_fixed_allowances: Annotated[str, Field(max_length=80)] | StrictInt = "0"

    is_insured: bool = True
    is_taxable: bool = True
    workshop_id: str | None = Field(default=None, max_length=36)
    work_location: str | None = Field(default=None, max_length=200)
    work_description: str | None = Field(default=None, max_length=300)
    weekly_hours: Annotated[str, Field(max_length=20)] | StrictInt | None = "44"
    conclusion_date: CalendarDate | None = None
    amendment_of_contract_id: str | None = Field(default=None, max_length=36)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator(
        "contract_number",
        "end_date",
        "workshop_id",
        "work_location",
        "work_description",
        "conclusion_date",
        "amendment_of_contract_id",
        "notes",
        mode="before",
    )
    @classmethod
    def normalize_optional(cls, value):
        return _empty_to_none(value)


class UpdateContractInput(StrictInput):
    contract_number: str | None = Field(default=None, min_length=1, max_length=50)
    contract_type: Literal["full_time", "part_time", "hourly", "project", "honorarium"] | None = None
    start_date: CalendarDate | None = None
    end_date: CalendarDate | None = None
    status: Literal["draft", "active", "terminated"] | None = None

    base_salary: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    daily_rate: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    housing_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    grocery_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    marital_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    child_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    tenure_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    custom_fixed_allowances: Annotated[str, Field(max_length=80)] | StrictInt | None = None

    is_insured: bool | None = None
    is_taxable: bool | None = None
    workshop_id: str | None = Field(default=None, max_length=36)
    work_location: str | None = Field(default=None, max_length=200)
    work_description: str | None = Field(default=None, max_length=300)
    weekly_hours: Annotated[str, Field(max_length=20)] | StrictInt | None = None
    conclusion_date: CalendarDate | None = None
    amendment_of_contract_id: str | None = Field(default=None, max_length=36)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator(
        "end_date",
        "workshop_id",
        "work_location",
        "work_description",
        "conclusion_date",
        "amendment_of_contract_id",
        "notes",
        mode="before",
    )
    @classmethod
    def normalize_optional(cls, value):
        return _empty_to_none(value)


class PayrollWorkshopInput(StrictInput):
    workshop_code: str = Field(min_length=4, max_length=20, pattern=r"^[0-9]{4,20}$")
    employer_name: str = Field(min_length=1, max_length=200)
    tamin_branch_code: str | None = Field(default=None, max_length=30)
    tamin_branch_name: str | None = Field(default=None, max_length=120)
    tax_office_code: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)
    active: bool = True


class UpdatePayrollWorkshopInput(StrictInput):
    workshop_code: str | None = Field(default=None, min_length=4, max_length=20, pattern=r"^[0-9]{4,20}$")
    employer_name: str | None = Field(default=None, min_length=1, max_length=200)
    tamin_branch_code: str | None = Field(default=None, max_length=30)
    tamin_branch_name: str | None = Field(default=None, max_length=120)
    tax_office_code: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)
    active: bool | None = None


class PayrollPaymentDraftInput(StrictInput):
    date: CalendarDate
    bank_account_id: str = Field(min_length=1, max_length=36)
    payroll_payable_account_id: str = Field(min_length=1, max_length=36)
    slip_ids: list[str] | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=500)
    expected_version: StrictInt = Field(ge=1)


class PayrollSettlementDraftInput(StrictInput):
    period_id: str = Field(min_length=1, max_length=36)
    date: CalendarDate
    settlement_expense_account_id: str = Field(min_length=1, max_length=36)
    payroll_payable_account_id: str = Field(min_length=1, max_length=36)
    used_leave_days: str = Field(default="0", pattern=r"^\d{1,4}(\.\d{1,2})?$")
    components: list[Literal["eydi_amount", "sanavat_amount", "leave_settlement_amount"]] | None = Field(
        default=None, min_length=1, max_length=3
    )
    description: str | None = Field(default=None, max_length=500)


class SettlementPaymentDraftInput(StrictInput):
    period_id: str = Field(min_length=1, max_length=36)
    date: CalendarDate
    bank_account_id: str = Field(min_length=1, max_length=36)
    payroll_payable_account_id: str = Field(min_length=1, max_length=36)
    description: str | None = Field(default=None, max_length=500)


class PayrollArrearsInput(StrictInput):
    source_run_ids: list[str] | None = Field(default=None, min_length=1, max_length=24)
    expected_version: StrictInt = Field(ge=1)


class PayrollAccrualDraftInput(StrictInput):
    date: CalendarDate | None = None
    settlement_expense_account_id: str = Field(min_length=1, max_length=36)
    benefits_provision_account_id: str = Field(min_length=1, max_length=36)
    include_leave: bool = False
    description: str | None = Field(default=None, max_length=500)


class PayrollRunCreateInput(StrictInput):
    period_id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=1, max_length=150)
    year: StrictInt = Field(ge=1300, le=1500)
    month: StrictInt = Field(ge=1, le=12)
    calculation_date: CalendarDate


class SlipProjectAllocationInput(StrictInput):
    dimension_id: str = Field(min_length=1, max_length=36)
    percentage: Annotated[str, Field(max_length=20)] | StrictInt


class PayrollSlipTimesheetInput(StrictInput):
    employee_id: str | None = Field(default=None, min_length=1, max_length=36)
    work_days: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    work_hours: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    overtime_hours: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    absence_days: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    paid_leave_days: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    unpaid_leave_days: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    advance_payment: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    loan_installment: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    other_deductions: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    bonus_amount: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    night_work_hours: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    holiday_work_hours: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    absence_hours: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    shift_type: (
        Literal["none", "morning_evening", "morning_evening_night", "morning_night", "evening_night"] | None
    ) = None
    project_allocations: list[SlipProjectAllocationInput] | None = Field(default=None, max_length=50)


class EmployeeTimesheetInput(PayrollSlipTimesheetInput):
    employee_id: str = Field(min_length=1, max_length=36)


class BatchTimesheetInput(StrictInput):
    slips: list[EmployeeTimesheetInput] = Field(min_length=1, max_length=500)


class PayrollPostJournalInput(StrictInput):
    accounts: dict[str, Annotated[str, Field(min_length=1, max_length=36)]] = Field(max_length=6)
    expected_version: StrictInt = Field(ge=1)


class ReversePayrollInput(StrictInput):
    target_amount: Annotated[str, Field(max_length=80)] | StrictInt
    target_mode: Literal["net", "gross"] = "net"
    decomposition_mode: Literal["custom_allowances", "base_salary"] = "custom_allowances"
    year: StrictInt | None = Field(default=None, ge=1300, le=1500)
    month: StrictInt = Field(default=1, ge=1, le=12)
    days_in_month: StrictInt | None = Field(default=None, ge=29, le=31)
    work_days: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    overtime_hours: Annotated[str, Field(max_length=40)] | StrictInt = "0"
    bonus_amount: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    advance_payment: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    loan_installment: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    other_deductions: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    period_id: str | None = Field(default=None, max_length=36)
    employee_id: str | None = Field(default=None, max_length=36)
    contract_type: Literal["full_time", "part_time", "hourly", "project", "honorarium"] = "full_time"
    is_insured: bool = True
    is_taxable: bool = True
    marital_status: Literal["single", "married"] | None = None
    children_count: StrictInt | None = Field(default=None, ge=0, le=50)
    is_veteran_or_child: bool | None = None
    is_foreign_national: bool | None = None
    is_science_park_staff: bool | None = None
    has_disability_charge: bool | None = None
    is_underdeveloped_region: bool | None = None
    is_retired: bool | None = None
    housing_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    grocery_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    marital_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    child_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    tenure_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None

    @field_validator("period_id", "employee_id", mode="before")
    @classmethod
    def normalize_optional_ids(cls, value):
        return _empty_to_none(value)


class TaxBracketInput(StrictInput):
    lower: Annotated[str, Field(max_length=80)] | StrictInt
    upper: Annotated[str, Field(max_length=80)] | StrictInt
    rate: Annotated[str, Field(max_length=20)] | StrictInt


class PayrollRateSetInput(StrictInput):
    jalali_year: StrictInt = Field(ge=1300, le=1500)
    effective_from: CalendarDate
    daily_min_wage: Annotated[str, Field(max_length=80)] | StrictInt
    monthly_grocery_allowance: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    monthly_housing_allowance: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    monthly_marital_allowance: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    monthly_child_allowance_per_child: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    daily_tenure_base: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    insurance_ceiling_multiplier: Annotated[str, Field(max_length=40)] | StrictInt = "7"
    insurance_ceiling: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    employee_insurance_rate: Annotated[str, Field(max_length=20)] | StrictInt = "0.07"
    employer_insurance_rate: Annotated[str, Field(max_length=20)] | StrictInt = "0.20"
    unemployment_insurance_rate: Annotated[str, Field(max_length=20)] | StrictInt = "0.03"
    standard_monthly_hours: Annotated[str, Field(max_length=20)] | StrictInt = "220"
    overtime_multiplier: Annotated[str, Field(max_length=20)] | StrictInt = "1.4"
    tax_exempt_threshold_monthly: Annotated[str, Field(max_length=80)] | StrictInt = "0"
    tax_brackets_monthly: list[TaxBracketInput] = Field(default_factory=list, max_length=20)
    source_reference: str = Field(default="", max_length=300)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def normalize_rate_notes(cls, value):
        return _empty_to_none(value)


class UpdatePayrollRateSetInput(StrictInput):
    jalali_year: StrictInt | None = Field(default=None, ge=1300, le=1500)
    effective_from: CalendarDate | None = None
    daily_min_wage: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    monthly_grocery_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    monthly_housing_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    monthly_marital_allowance: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    monthly_child_allowance_per_child: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    daily_tenure_base: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    insurance_ceiling_multiplier: Annotated[str, Field(max_length=40)] | StrictInt | None = None
    insurance_ceiling: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    employee_insurance_rate: Annotated[str, Field(max_length=20)] | StrictInt | None = None
    employer_insurance_rate: Annotated[str, Field(max_length=20)] | StrictInt | None = None
    unemployment_insurance_rate: Annotated[str, Field(max_length=20)] | StrictInt | None = None
    standard_monthly_hours: Annotated[str, Field(max_length=20)] | StrictInt | None = None
    overtime_multiplier: Annotated[str, Field(max_length=20)] | StrictInt | None = None
    tax_exempt_threshold_monthly: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    tax_brackets_monthly: list[TaxBracketInput] | None = Field(default=None, max_length=20)
    source_reference: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("notes", mode="before")
    @classmethod
    def normalize_update_rate_notes(cls, value):
        return _empty_to_none(value)


class VerifyPayrollRateSetInput(StrictInput):
    expected_version: StrictInt = Field(ge=1)
    source_reference: str | None = Field(default=None, max_length=300)


class ImportPayrollRateDraftInput(StrictInput):
    jalali_year: StrictInt = Field(ge=1300, le=1500)
    effective_from: CalendarDate | None = None
    source_reference: str = Field(default="", max_length=300)
    rates: dict[str, object] = Field(default_factory=dict)
    signature: str | None = Field(default=None, max_length=256)
