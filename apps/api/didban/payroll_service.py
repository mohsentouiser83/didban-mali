"""Service layer for employee master data, employment contracts, and periodic payroll runs."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import jdatetime
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_models import Draft
from .accounting_service import capabilities
from .dimensions_models import Dimension
from .errors import require
from .loan_ledger import KIND_FIELD, employee_has_loans, sync_slip_loans
from .money_type import canonical_money
from .numbering_service import allocate_number
from .operation_models import OperationDraft
from .payroll_engine import (
    calculate_end_of_service,
    calculate_reverse_payroll,
    calculate_slip,
    d,
    resolve_payroll_rates,
    round_irr,
)
from .payroll_exports import build_tamin_dbf_zip, build_tax_zip
from .payroll_models import (
    CompanyPayrollWorkshop,
    Employee,
    EmployeeContract,
    PayrollRun,
    PayrollSlip,
)
from .payroll_rate_service import (
    RATE_DISCLAIMER_UNVERIFIED,
    RATE_DISCLAIMER_VERIFIED,
    rate_set_to_snapshot,
    select_rate_set_for_date,
)
from .period_lock_service import require_open_period
from .posting_models import NativeJournal
from .security import require_payroll_access
from .services import check_version, get_entity
from .workflow import audit


def serialize_employee(emp: Employee) -> dict[str, Any]:
    return {
        "id": emp.id,
        "company_id": emp.company_id,
        "employee_code": emp.employee_code,
        "first_name": emp.first_name,
        "last_name": emp.last_name,
        "full_name": f"{emp.first_name} {emp.last_name}".strip(),
        "identity_type": emp.identity_type,
        "national_id": emp.national_id,
        "father_name": emp.father_name,
        "birth_date": str(emp.birth_date) if emp.birth_date else None,
        "hire_date": str(emp.hire_date) if emp.hire_date else None,
        "insurance_number": emp.insurance_number,
        "phone": emp.phone,
        "iban": emp.iban,
        "bank_name": emp.bank_name,
        "account_number": emp.account_number,
        "job_title": emp.job_title,
        "department": emp.department,
        "marital_status": emp.marital_status,
        "children_count": emp.children_count,
        "active": emp.active,
        "is_veteran_or_child": emp.is_veteran_or_child,
        "is_foreign_national": emp.is_foreign_national,
        "is_science_park_staff": emp.is_science_park_staff,
        "has_disability_charge": emp.has_disability_charge,
        "is_underdeveloped_region": emp.is_underdeveloped_region,
        "is_retired": emp.is_retired,
        "version": emp.version,
    }


def serialize_workshop(row: CompanyPayrollWorkshop) -> dict[str, Any]:
    return {
        "id": row.id,
        "company_id": row.company_id,
        "workshop_code": row.workshop_code,
        "employer_name": row.employer_name,
        "tamin_branch_code": row.tamin_branch_code,
        "tamin_branch_name": row.tamin_branch_name,
        "tax_office_code": row.tax_office_code,
        "address": row.address,
        "active": row.active,
        "version": row.version,
    }


def serialize_contract(con: EmployeeContract) -> dict[str, Any]:
    return {
        "id": con.id,
        "company_id": con.company_id,
        "employee_id": con.employee_id,
        "contract_number": con.contract_number,
        "contract_type": con.contract_type,
        "start_date": str(con.start_date),
        "end_date": str(con.end_date) if con.end_date else None,
        "status": con.status,
        "base_salary": con.base_salary,
        "daily_rate": con.daily_rate,
        "housing_allowance": con.housing_allowance,
        "grocery_allowance": con.grocery_allowance,
        "marital_allowance": con.marital_allowance,
        "child_allowance": con.child_allowance,
        "tenure_allowance": con.tenure_allowance,
        "custom_fixed_allowances": con.custom_fixed_allowances,
        "is_insured": con.is_insured,
        "is_taxable": con.is_taxable,
        "workshop_id": con.workshop_id,
        "work_location": con.work_location,
        "work_description": con.work_description,
        "weekly_hours": con.weekly_hours or "44",
        "conclusion_date": str(con.conclusion_date) if con.conclusion_date else None,
        "amendment_of_contract_id": con.amendment_of_contract_id,
        "notes": con.notes,
        "version": con.version,
    }


def serialize_run(run: PayrollRun, slips_count: int | None = None) -> dict[str, Any]:
    snap = run.rate_snapshot if isinstance(run.rate_snapshot, dict) else None
    rate_status = run.rate_status or "unverified_period_rates"
    rate_table_year = snap.get("jalali_year") if snap else run.year
    disclaimer = (
        RATE_DISCLAIMER_UNVERIFIED if rate_status == "unverified_period_rates" else RATE_DISCLAIMER_VERIFIED
    )
    res: dict[str, Any] = {
        "id": run.id,
        "company_id": run.company_id,
        "period_id": run.period_id,
        "title": run.title,
        "year": run.year,
        "month": run.month,
        "calculation_date": str(run.calculation_date),
        "status": run.status,
        "total_gross": run.total_gross,
        "total_employee_insurance": run.total_employee_insurance,
        "total_employer_insurance": run.total_employer_insurance,
        "total_tax": run.total_tax,
        "total_other_deductions": run.total_other_deductions,
        "total_net": run.total_net,
        "journal_id": run.journal_id,
        "created_by_user_id": run.created_by_user_id,
        "rate_set_id": run.rate_set_id,
        "rate_set_version": run.rate_set_version,
        "rate_table_year": rate_table_year,
        "rate_status": rate_status,
        "calculation_disclaimer": disclaimer,
        "version": run.version,
    }
    if slips_count is not None:
        res["slips_count"] = slips_count
    return res


def _slip_timesheet_dict(slip: PayrollSlip) -> dict[str, Any]:
    """Build the engine timesheet input from a stored slip."""
    return {
        "work_days": slip.work_days,
        "work_hours": slip.work_hours,
        "overtime_hours": slip.overtime_hours,
        "night_work_hours": slip.night_work_hours,
        "holiday_work_hours": slip.holiday_work_hours,
        "absence_hours": slip.absence_hours,
        "shift_type": slip.shift_type or "none",
        "advance_payment": slip.advance_payment,
        "loan_installment": slip.loan_installment,
        "other_deductions": slip.other_deductions,
        "bonus_amount": slip.bonus_amount,
        "arrears_amount": slip.arrears_amount or "0",
    }


# --- Retroactive salary arrears (مابهالتفاوت حقوق معوق) ---


def _contract_for_month(
    db: Session, company: str, employee_id: str, start: date, end: date
) -> EmployeeContract | None:
    return db.scalar(
        select(EmployeeContract)
        .where(
            EmployeeContract.company_id == company,
            EmployeeContract.employee_id == employee_id,
            EmployeeContract.start_date <= end,
            (EmployeeContract.end_date.is_(None)) | (EmployeeContract.end_date >= start),
        )
        .order_by(EmployeeContract.start_date.desc(), EmployeeContract.created_at.desc())
        .limit(1)
    )


def _applied_arrears_sources(db: Session, company: str, employee_id: str, exclude_slip_id: str) -> set[str]:
    used: set[str] = set()
    for other in db.scalars(
        select(PayrollSlip).where(PayrollSlip.company_id == company, PayrollSlip.employee_id == employee_id)
    ):
        if other.id == exclude_slip_id:
            continue
        for row in (other.arrears_detail or {}).get("months", []):
            used.add(row.get("source_run_id"))
    return used


def calculate_slip_arrears(
    db: Session,
    company: str,
    run: PayrollRun,
    slip: PayrollSlip,
    source_run_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Recompute earlier months of the same employee with the contract/rates now in force and return gross differences."""
    emp = get_entity(db, Employee, company, slip.employee_id)
    stmt = (
        select(PayrollSlip, PayrollRun)
        .join(
            PayrollRun,
            (PayrollRun.company_id == PayrollSlip.company_id) & (PayrollRun.id == PayrollSlip.payroll_run_id),
        )
        .where(
            PayrollSlip.company_id == company,
            PayrollSlip.employee_id == slip.employee_id,
            PayrollRun.status.in_(("approved", "posted")),
            (PayrollRun.year < run.year) | ((PayrollRun.year == run.year) & (PayrollRun.month < run.month)),
        )
        .order_by(PayrollRun.year, PayrollRun.month)
    )
    if source_run_ids:
        stmt = stmt.where(PayrollRun.id.in_(source_run_ids))
    else:
        stmt = stmt.where(PayrollRun.year == run.year)
    pairs = db.execute(stmt).all()
    already = _applied_arrears_sources(db, company, slip.employee_id, slip.id)
    months: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    total = Decimal(0)
    for old, src in pairs:
        if src.id in already:
            skipped.append({"source_run_id": src.id, "title": src.title, "reason": "already_applied"})
            continue
        month_start = jdatetime.date(src.year, src.month, 1).togregorian()
        days_in_month = _month_days(src.year, src.month)
        month_end = month_start + timedelta(days=days_in_month - 1)
        con = _contract_for_month(db, company, emp.id, month_start, month_end)
        if con is None:
            skipped.append({"source_run_id": src.id, "title": src.title, "reason": "no_contract"})
            continue
        rate_set = select_rate_set_for_date(db, company, src.calculation_date, jalali_year=src.year)
        period = db.get(m.Period, src.period_id)
        timesheet = _slip_timesheet_dict(old) | {"bonus_amount": "0", "arrears_amount": "0"}
        calc = calculate_slip(
            serialize_employee(emp),
            serialize_contract(con),
            timesheet,
            days_in_month=days_in_month,
            year=src.year,
            custom_rates=period.payroll_rates if period else None,
            rate_set=rate_set_to_snapshot(rate_set) if rate_set else src.rate_snapshot,
        )
        old_gross = d(old.gross_pay) - d(old.bonus_amount) - d(old.arrears_amount or 0)
        new_gross = d(calc["gross_pay"])
        diff = new_gross - old_gross
        if diff == 0:
            continue
        total += diff
        months.append(
            {
                "source_run_id": src.id,
                "source_slip_id": old.id,
                "title": src.title,
                "year": src.year,
                "month": src.month,
                "contract_id": con.id,
                "rate_set_id": rate_set.id if rate_set else None,
                "old_gross": canonical_money(old_gross),
                "new_gross": canonical_money(new_gross),
                "difference": canonical_money(diff),
            }
        )
    return {
        "employee_id": emp.id,
        "target_run_id": run.id,
        "target_slip_id": slip.id,
        "months": months,
        "skipped": skipped,
        "total": canonical_money(total) if total >= 0 else "-" + canonical_money(-total),
        "overpaid": total < 0,
    }


def _target_slip(db: Session, company: str, run_id: str, slip_id: str) -> tuple[PayrollRun, PayrollSlip]:
    run = get_entity(db, PayrollRun, company, run_id)
    slip = get_entity(db, PayrollSlip, company, slip_id)
    require(slip.payroll_run_id == run.id, "not_found", "فیش در این لیست حقوق پیدا نشد.", 404)
    return run, slip


def preview_slip_arrears(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
    slip_id: str,
    source_run_ids: list[str] | None = None,
) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    run, slip = _target_slip(db, company, run_id, slip_id)
    return calculate_slip_arrears(db, company, run, slip, source_run_ids)


def apply_slip_arrears(
    db: Session, company: str, user: m.User, run_id: str, slip_id: str, data: dict[str, Any]
) -> dict[str, Any]:
    """Add retroactive arrears to an editable slip as a taxable/insurable earning, with per-month evidence."""
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ویرایش فیش حقوق ندارید.", 403)
    run, slip = _target_slip(db, company, run_id, slip_id)
    check_version(slip, data["expected_version"])
    _require_editable_run(db, company, run)
    calc = calculate_slip_arrears(db, company, run, slip, data.get("source_run_ids"))
    require(bool(calc["months"]), "no_arrears", "مابهالتفاوتی برای ماههای انتخابشده وجود ندارد.", 409)
    require(
        not calc["overpaid"],
        "arrears_overpaid",
        "جمع مابهالتفاوت منفی است (اضافهپرداخت). مبلغ را بهصورت «سایر کسورات» در فیش وارد کنید.",
        409,
    )
    slip.arrears_amount = calc["total"]
    slip.arrears_detail = {"months": calc["months"], "applied_by": user.id}
    _recalculate_slip(db, company, run, slip, verify_attendance=False)
    slip.version += 1
    db.flush()
    _refresh_run_totals(db, company, run)
    audit(
        db,
        company,
        user.id,
        "payroll_slip.arrears_applied",
        slip.id,
        {"amount": calc["total"], "months": len(calc["months"])},
    )
    return serialize_slip(slip, get_entity(db, Employee, company, slip.employee_id)) | {"arrears": calc}


def clear_slip_arrears(
    db: Session, company: str, user: m.User, run_id: str, slip_id: str, expected_version: int
) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ویرایش فیش حقوق ندارید.", 403)
    run, slip = _target_slip(db, company, run_id, slip_id)
    check_version(slip, expected_version)
    _require_editable_run(db, company, run)
    slip.arrears_amount = "0"
    slip.arrears_detail = {}
    _recalculate_slip(db, company, run, slip, verify_attendance=False)
    slip.version += 1
    db.flush()
    _refresh_run_totals(db, company, run)
    audit(db, company, user.id, "payroll_slip.arrears_cleared", slip.id)
    return serialize_slip(slip, get_entity(db, Employee, company, slip.employee_id))


def _normalize_slip_project_allocations(
    db: Session, company: str, raw_allocations: list[dict[str, Any]]
) -> list[dict[str, str]]:
    """Validate project dimension references and percentages (0 < pct <= 100, total <= 100)."""
    seen: set[str] = set()
    total_pct = Decimal("0")
    normalized: list[dict[str, str]] = []
    for entry in raw_allocations:
        dim_id = str(entry["dimension_id"]).strip()
        require(
            dim_id not in seen, "duplicate_project_allocation", "تکرار پروژه در تسهیم حقوق مجاز نیست.", 422
        )
        seen.add(dim_id)
        dim = db.scalar(
            select(Dimension).where(
                Dimension.company_id == company,
                Dimension.id == dim_id,
                Dimension.active.is_(True),
            )
        )
        require(dim is not None, "dimension_not_found", "پروژه یا مرکز هزینه انتخاب‌شده معتبر نیست.", 404)
        pct = d(entry["percentage"])
        require(
            pct > Decimal("0") and pct <= Decimal("100"),
            "invalid_allocation_percentage",
            "درصد تسهیم باید بین ۰ تا ۱۰۰ باشد.",
            422,
        )
        total_pct += pct
        normalized.append(
            {
                "dimension_id": dim.id,
                "dimension_code": dim.code,
                "dimension_name": dim.name,
                "percentage": str(pct.normalize()),
            }
        )
    require(
        total_pct <= Decimal("100"),
        "allocation_exceeds_100",
        "جمع درصد تسهیم پروژه‌ها نمی‌تواند از ۱۰۰ بیشتر باشد.",
        422,
    )
    return normalized


def _enrich_slip_project_allocations(slip: PayrollSlip) -> list[dict[str, str]]:
    """Attach computed employer-cost share in IRR to each stored project allocation."""
    raw = slip.project_allocations or []
    if not raw:
        return []
    total_employer_cost = d(slip.gross_pay) + d(slip.employer_insurance)
    enriched: list[dict[str, str]] = []
    for entry in raw:
        pct = d(entry.get("percentage"))
        allocated_cost = (total_employer_cost * pct / Decimal("100")).quantize(Decimal("1"))
        enriched.append(
            {
                "dimension_id": str(entry.get("dimension_id", "")),
                "dimension_code": str(entry.get("dimension_code", "")),
                "dimension_name": str(entry.get("dimension_name", "")),
                "percentage": str(entry.get("percentage", "0")),
                "allocated_cost_irr": canonical_money(allocated_cost),
            }
        )
    return enriched


def serialize_slip(slip: PayrollSlip, emp: Employee | None = None) -> dict[str, Any]:
    data = {
        "id": slip.id,
        "company_id": slip.company_id,
        "payroll_run_id": slip.payroll_run_id,
        "employee_id": slip.employee_id,
        "contract_id": slip.contract_id,
        "work_days": slip.work_days,
        "work_hours": slip.work_hours,
        "overtime_hours": slip.overtime_hours,
        "absence_days": slip.absence_days,
        "paid_leave_days": slip.paid_leave_days,
        "unpaid_leave_days": slip.unpaid_leave_days,
        "advance_payment": slip.advance_payment,
        "loan_installment": slip.loan_installment,
        "other_deductions": slip.other_deductions,
        "bonus_amount": slip.bonus_amount,
        "arrears_amount": slip.arrears_amount or "0",
        "arrears_detail": slip.arrears_detail or {},
        "night_work_hours": slip.night_work_hours,
        "holiday_work_hours": slip.holiday_work_hours,
        "absence_hours": slip.absence_hours,
        "shift_type": slip.shift_type or "none",
        "base_pay": slip.base_pay,
        "housing_pay": slip.housing_pay,
        "grocery_pay": slip.grocery_pay,
        "marital_pay": slip.marital_pay,
        "child_pay": slip.child_pay,
        "tenure_pay": slip.tenure_pay,
        "overtime_pay": slip.overtime_pay,
        "night_work_pay": slip.night_work_pay,
        "holiday_work_pay": slip.holiday_work_pay,
        "shift_pay": slip.shift_pay,
        "absence_deduction": slip.absence_deduction,
        "gross_pay": slip.gross_pay,
        "insured_earnings": slip.insured_earnings,
        "taxable_earnings": slip.taxable_earnings,
        "employee_insurance": slip.employee_insurance,
        "employer_insurance": slip.employer_insurance,
        "payroll_tax": slip.payroll_tax,
        "total_deductions": slip.total_deductions,
        "net_pay": slip.net_pay,
        "uncollected_deductions": slip.uncollected_deductions,
        "status": slip.status,
        "attendance_status": slip.attendance_status,
        "applied_exemptions": slip.applied_exemptions or {},
        "contract_snapshot": slip.contract_snapshot or {},
        "calculation_meta": slip.calculation_meta or {},
        "project_allocations": _enrich_slip_project_allocations(slip),
        "payment_journal_id": slip.payment_journal_id,
        "version": slip.version,
    }
    if emp:
        data["employee_code"] = emp.employee_code
        data["employee_name"] = f"{emp.first_name} {emp.last_name}".strip()
        data["job_title"] = emp.job_title
        data["department"] = emp.department
    return data


def list_workshops(db: Session, company: str, user: m.User) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    rows = db.scalars(
        select(CompanyPayrollWorkshop)
        .where(CompanyPayrollWorkshop.company_id == company)
        .order_by(CompanyPayrollWorkshop.active.desc(), CompanyPayrollWorkshop.workshop_code.asc())
    ).all()
    return {"items": [serialize_workshop(r) for r in rows]}


def add_workshop(db: Session, company: str, user: m.User, data: dict[str, Any]) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه تعریف کارگاه حقوق ندارید.", 403)
    code = data["workshop_code"].strip()
    require(set(code) != {"0"}, "invalid_workshop_code", "کد کارگاه نمی‌تواند صفر پیش‌فرض باشد.")
    existing = db.scalar(
        select(CompanyPayrollWorkshop.id).where(
            CompanyPayrollWorkshop.company_id == company,
            CompanyPayrollWorkshop.workshop_code == code,
        )
    )
    require(existing is None, "duplicate_workshop_code", "این کد کارگاه قبلاً ثبت شده است.", 409)
    row = CompanyPayrollWorkshop(
        company_id=company,
        workshop_code=code,
        employer_name=data["employer_name"].strip(),
        tamin_branch_code=data.get("tamin_branch_code"),
        tamin_branch_name=data.get("tamin_branch_name"),
        tax_office_code=data.get("tax_office_code"),
        address=data.get("address"),
        active=bool(data.get("active", True)),
    )
    db.add(row)
    db.flush()
    audit(db, company, user.id, "payroll_workshop.created", row.id, {"workshop_code": code})
    return serialize_workshop(row)


def update_workshop(
    db: Session, company: str, user: m.User, workshop_id: str, data: dict[str, Any], expected_version: int
) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ویرایش کارگاه حقوق ندارید.", 403)
    row = get_entity(db, CompanyPayrollWorkshop, company, workshop_id)
    check_version(row, expected_version)
    if "workshop_code" in data and data["workshop_code"] is not None:
        code = data["workshop_code"].strip()
        require(set(code) != {"0"}, "invalid_workshop_code", "کد کارگاه نمی‌تواند صفر پیش‌فرض باشد.")
        dup = db.scalar(
            select(CompanyPayrollWorkshop.id).where(
                CompanyPayrollWorkshop.company_id == company,
                CompanyPayrollWorkshop.workshop_code == code,
                CompanyPayrollWorkshop.id != row.id,
            )
        )
        require(dup is None, "duplicate_workshop_code", "این کد کارگاه قبلاً ثبت شده است.", 409)
        row.workshop_code = code
    if "employer_name" in data and data["employer_name"] is not None:
        row.employer_name = data["employer_name"].strip()
    for field in ("tamin_branch_code", "tamin_branch_name", "tax_office_code", "address"):
        if field in data:
            val = data[field]
            row_val = val.strip() if isinstance(val, str) and val.strip() else None
            setattr(row, field, row_val)
    if "active" in data and data["active"] is not None:
        row.active = bool(data["active"])
    row.version += 1
    db.flush()
    audit(db, company, user.id, "payroll_workshop.updated", row.id, {"version": row.version})
    return serialize_workshop(row)


# --- Employee Operations ---


def add_employee(db: Session, company: str, user: m.User, data: dict[str, Any]) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه مدیریت کارمندان ندارید.", 403)
    if data.get("birth_date") and data.get("hire_date"):
        require(
            data["hire_date"] >= data["birth_date"],
            "invalid_employee_dates",
            "تاریخ استخدام نباید پیش از تاریخ تولد باشد.",
        )
    if data.get("national_id"):
        require(
            not db.scalar(
                select(Employee.id).where(
                    Employee.company_id == company,
                    Employee.national_id == data["national_id"],
                )
            ),
            "duplicate_national_id",
            "این کد ملی قبلاً برای کارمند دیگری ثبت شده است.",
            409,
        )

    emp = Employee(
        company_id=company,
        employee_code=allocate_number(db, company, "personnel", Employee, "employee_code"),
        first_name=data["first_name"],
        last_name=data["last_name"],
        identity_type=data.get("identity_type", "national_id"),
        national_id=data.get("national_id"),
        father_name=data.get("father_name"),
        birth_date=data.get("birth_date"),
        hire_date=data.get("hire_date"),
        insurance_number=data.get("insurance_number"),
        phone=data.get("phone"),
        iban=data.get("iban"),
        bank_name=data.get("bank_name"),
        account_number=data.get("account_number"),
        job_title=data.get("job_title"),
        department=data.get("department"),
        marital_status=data.get("marital_status", "single"),
        children_count=int(data.get("children_count") or 0),
        active=data.get("active", True),
        is_veteran_or_child=bool(data.get("is_veteran_or_child", False)),
        is_foreign_national=bool(data.get("is_foreign_national", False)),
        is_science_park_staff=bool(data.get("is_science_park_staff", False)),
        has_disability_charge=bool(data.get("has_disability_charge", False)),
        is_underdeveloped_region=bool(data.get("is_underdeveloped_region", False)),
        is_retired=bool(data.get("is_retired", False)),
    )
    db.add(emp)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "employee.created",
        emp.id,
        {"code": emp.employee_code, "name": f"{emp.first_name} {emp.last_name}"},
    )
    return serialize_employee(emp)


def list_employees(
    db: Session,
    company: str,
    user: m.User,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    active_only: bool = False,
) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    stmt = select(Employee).where(Employee.company_id == company)
    if active_only:
        stmt = stmt.where(Employee.active.is_(True))
    if search:
        s = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Employee.employee_code.ilike(s),
                Employee.first_name.ilike(s),
                Employee.last_name.ilike(s),
                Employee.national_id.ilike(s),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(Employee.employee_code.asc()).offset(offset).limit(limit)).all()
    return {"items": [serialize_employee(emp) for emp in items], "total": total}


def get_employee(db: Session, company: str, employee_id: str, user: m.User | None = None) -> dict[str, Any]:
    if user is not None:
        require_payroll_access(db, company, user)
    emp = get_entity(db, Employee, company, employee_id)
    contracts = db.scalars(
        select(EmployeeContract)
        .where(
            EmployeeContract.company_id == company,
            EmployeeContract.employee_id == employee_id,
        )
        .order_by(EmployeeContract.start_date.desc())
    ).all()
    res = serialize_employee(emp)
    res["contracts"] = [serialize_contract(c) for c in contracts]
    return res


def update_employee(
    db: Session,
    company: str,
    user: m.User,
    employee_id: str,
    data: dict[str, Any],
    expected_version: int | None = None,
) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ویرایش کارمند ندارید.", 403)
    emp = get_entity(db, Employee, company, employee_id)
    if expected_version is not None:
        check_version(emp, expected_version)

    required_fields = (
        "first_name",
        "last_name",
        "identity_type",
        "marital_status",
        "children_count",
        "active",
        "is_veteran_or_child",
        "is_foreign_national",
        "is_science_park_staff",
        "has_disability_charge",
        "is_underdeveloped_region",
        "is_retired",
    )
    optional_fields = (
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
    )
    for field in required_fields:
        if field in data:
            require(
                data[field] is not None,
                "invalid_field_value",
                f"مقدار فیلد اجباری «{field}» نمی‌تواند خالی باشد.",
            )
            setattr(emp, field, data[field])

    for field in optional_fields:
        if field in data:
            val = data[field]
            if isinstance(val, str) and not val.strip():
                val = None
            if field == "national_id" and val is not None:
                dup = db.scalar(
                    select(Employee.id).where(
                        Employee.company_id == company,
                        Employee.national_id == val,
                        Employee.id != emp.id,
                    )
                )
                require(
                    not dup, "duplicate_national_id", "این کد ملی قبلاً برای کارمند دیگری ثبت شده است.", 409
                )
            setattr(emp, field, val)

    if emp.birth_date and emp.hire_date:
        require(
            emp.hire_date >= emp.birth_date,
            "invalid_employee_dates",
            "تاریخ استخدام نباید پیش از تاریخ تولد باشد.",
        )

    emp.version += 1
    db.flush()
    audit(db, company, user.id, "employee.updated", emp.id, {"version": emp.version})
    return serialize_employee(emp)


def delete_employee(
    db: Session,
    company: str,
    user: m.User,
    employee_id: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه حذف کارمند ندارید.", 403)
    emp = get_entity(db, Employee, company, employee_id)
    if expected_version is not None:
        check_version(emp, expected_version)
    # Check if there are contracts or slips
    has_contracts = db.scalar(
        select(EmployeeContract.id)
        .where(EmployeeContract.company_id == company, EmployeeContract.employee_id == employee_id)
        .limit(1)
    )
    has_slips = db.scalar(
        select(PayrollSlip.id)
        .where(PayrollSlip.company_id == company, PayrollSlip.employee_id == employee_id)
        .limit(1)
    )
    if has_contracts or has_slips or employee_has_loans(db, company, employee_id):
        emp.active = False
        emp.version += 1
        db.flush()
        audit(db, company, user.id, "employee.deactivated", emp.id, {"reason": "has_dependencies"})
        return {"status": "deactivated", "employee_id": employee_id, "version": emp.version}

    db.delete(emp)
    db.flush()
    audit(db, company, user.id, "employee.deleted", employee_id, {"code": emp.employee_code})
    return {"status": "deleted", "employee_id": employee_id}


# --- Contract Operations ---


def _validate_contract_parent(
    db: Session, company: str, employee_id: str, parent_id: str | None, contract_id: str | None = None
) -> None:
    seen = {contract_id} if contract_id else set()
    while parent_id:
        require(
            parent_id not in seen, "contract_amendment_cycle", "زنجیرهٔ الحاقیه نمی‌تواند به خودش برگردد.", 409
        )
        seen.add(parent_id)
        parent = get_entity(db, EmployeeContract, company, parent_id)
        require(
            parent.employee_id == employee_id,
            "contract_employee_mismatch",
            "الحاقیه باید متعلق به همان کارمند باشد.",
        )
        parent_id = parent.amendment_of_contract_id


def add_contract(db: Session, company: str, user: m.User, data: dict[str, Any]) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه مدیریت قراردادها ندارید.", 403)
    emp = get_entity(db, Employee, company, data["employee_id"])
    if data.get("end_date") is not None:
        require(
            data["end_date"] >= data["start_date"],
            "invalid_contract_dates",
            "تاریخ پایان قرارداد نباید پیش از تاریخ شروع باشد.",
        )
    if data.get("workshop_id"):
        get_entity(db, CompanyPayrollWorkshop, company, data["workshop_id"])
    if data.get("amendment_of_contract_id"):
        _validate_contract_parent(db, company, emp.id, data["amendment_of_contract_id"])
    contract = EmployeeContract(
        company_id=company,
        employee_id=emp.id,
        contract_number=allocate_number(
            db, company, "employee_contract", EmployeeContract, "contract_number"
        ),
        contract_type=data.get("contract_type", "full_time"),
        start_date=data["start_date"],
        end_date=data.get("end_date"),
        status=data.get("status", "active"),
        base_salary=canonical_money(data.get("base_salary", 0)),
        daily_rate=canonical_money(data.get("daily_rate", 0)),
        housing_allowance=canonical_money(data.get("housing_allowance", 0)),
        grocery_allowance=canonical_money(data.get("grocery_allowance", 0)),
        marital_allowance=canonical_money(data.get("marital_allowance", 0)),
        child_allowance=canonical_money(data.get("child_allowance", 0)),
        tenure_allowance=canonical_money(data.get("tenure_allowance", 0)),
        custom_fixed_allowances=canonical_money(data.get("custom_fixed_allowances", 0)),
        is_insured=bool(data.get("is_insured", True)),
        is_taxable=bool(data.get("is_taxable", True)),
        workshop_id=data.get("workshop_id"),
        work_location=data.get("work_location"),
        work_description=data.get("work_description"),
        weekly_hours=canonical_money(data["weekly_hours"]) if data.get("weekly_hours") is not None else "44",
        conclusion_date=data.get("conclusion_date"),
        amendment_of_contract_id=data.get("amendment_of_contract_id"),
        notes=data.get("notes"),
    )
    db.add(contract)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "contract.created",
        contract.id,
        {"contract_number": contract.contract_number, "employee_id": emp.id},
    )
    return serialize_contract(contract)


def list_contracts(
    db: Session,
    company: str,
    user: m.User,
    employee_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    stmt = (
        select(EmployeeContract, Employee)
        .join(Employee, EmployeeContract.employee_id == Employee.id)
        .where(EmployeeContract.company_id == company)
    )
    if employee_id:
        stmt = stmt.where(EmployeeContract.employee_id == employee_id)
    if status:
        stmt = stmt.where(EmployeeContract.status == status)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(EmployeeContract.start_date.desc()).offset(offset).limit(limit)).all()
    items = []
    for con, emp in rows:
        c_dict = serialize_contract(con)
        c_dict["employee_code"] = emp.employee_code
        c_dict["employee_name"] = f"{emp.first_name} {emp.last_name}".strip()
        items.append(c_dict)
    return {"items": items, "total": total}


def get_contract(db: Session, company: str, contract_id: str, user: m.User | None = None) -> dict[str, Any]:
    if user is not None:
        require_payroll_access(db, company, user)
    con = get_entity(db, EmployeeContract, company, contract_id)
    emp = get_entity(db, Employee, company, con.employee_id)
    res = serialize_contract(con)
    res["employee_code"] = emp.employee_code
    res["employee_name"] = f"{emp.first_name} {emp.last_name}".strip()
    return res


def update_contract(
    db: Session,
    company: str,
    user: m.User,
    contract_id: str,
    data: dict[str, Any],
    expected_version: int | None = None,
) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ویرایش قرارداد ندارید.", 403)
    if data.get("amendment_of_contract_id"):
        db.execute(select(m.Company.id).where(m.Company.id == company).with_for_update())
    con = get_entity(db, EmployeeContract, company, contract_id)
    if expected_version is not None:
        check_version(con, expected_version)

    required_fields = ("contract_type", "start_date", "status", "is_insured", "is_taxable")
    for field in required_fields:
        if field in data:
            require(
                data[field] is not None,
                "invalid_field_value",
                f"مقدار فیلد اجباری «{field}» نمی‌تواند خالی باشد.",
            )
            setattr(con, field, data[field])

    for optional_field in (
        "end_date",
        "notes",
        "workshop_id",
        "work_location",
        "work_description",
        "conclusion_date",
        "amendment_of_contract_id",
    ):
        if optional_field in data:
            val = data[optional_field]
            if isinstance(val, str) and not val.strip():
                val = None
            if optional_field == "workshop_id" and val is not None:
                get_entity(db, CompanyPayrollWorkshop, company, val)
            if optional_field == "amendment_of_contract_id" and val is not None:
                _validate_contract_parent(db, company, con.employee_id, val, con.id)
            setattr(con, optional_field, val)
    if "weekly_hours" in data and data["weekly_hours"] is not None:
        con.weekly_hours = canonical_money(data["weekly_hours"])

    for money_field in (
        "base_salary",
        "daily_rate",
        "housing_allowance",
        "grocery_allowance",
        "marital_allowance",
        "child_allowance",
        "tenure_allowance",
        "custom_fixed_allowances",
    ):
        if money_field in data:
            require(
                data[money_field] is not None,
                "invalid_field_value",
                f"مبلغ «{money_field}» نمی‌تواند خالی باشد.",
            )
            setattr(con, money_field, canonical_money(data[money_field]))

    if con.end_date is not None:
        require(
            con.end_date >= con.start_date,
            "invalid_contract_dates",
            "تاریخ پایان قرارداد نباید پیش از تاریخ شروع باشد.",
        )

    con.version += 1
    db.flush()
    audit(db, company, user.id, "contract.updated", con.id, {"version": con.version})
    return serialize_contract(con)


# --- Payroll Runs & Slips Operations ---


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    start = jdatetime.date(year, month, 1).togregorian()
    next_month = jdatetime.date(year + (month == 12), month % 12 + 1, 1).togregorian()
    return start, next_month


def _month_days(year: int, month: int) -> int:
    start, end = _month_bounds(year, month)
    return (end - start).days


def create_payroll_run(db: Session, company: str, user: m.User, data: dict[str, Any]) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ایجاد لیست حقوق ندارید.", 403)

    # Check period
    period = get_entity(db, m.Period, company, data["period_id"])
    year = int(data["year"])
    month = int(data["month"])
    month_start, next_month = _month_bounds(year, month)
    calculation_date = data["calculation_date"]
    require_open_period(db, company, period.id)
    require(
        period.start <= calculation_date <= period.end
        and month_start <= calculation_date
        and period.start < next_month,
        "payroll_date_outside_period",
        "ماه حقوق و تاریخ محاسبه را متناسب با دورهٔ مالی انتخاب کنید.",
    )
    contract_date = min(calculation_date, next_month - timedelta(days=1))

    require(
        not db.scalar(
            select(PayrollRun.id).where(
                PayrollRun.company_id == company,
                PayrollRun.year == year,
                PayrollRun.month == month,
            )
        ),
        "duplicate_payroll_run",
        f"لیست حقوق برای دوره {year}/{month:02d} قبلاً ایجاد شده است.",
        409,
    )

    selected_rate_set = select_rate_set_for_date(db, company, calculation_date, jalali_year=year)
    rate_snapshot = rate_set_to_snapshot(selected_rate_set) if selected_rate_set else None
    _, _, resolved_rate_status = resolve_payroll_rates(
        year=year,
        custom_rates=period.payroll_rates,
        rate_set=rate_snapshot,
    )

    run = PayrollRun(
        company_id=company,
        period_id=period.id,
        title=data["title"],
        year=year,
        month=month,
        calculation_date=data["calculation_date"],
        status="draft",
        created_by_user_id=user.id,
        rate_set_id=selected_rate_set.id if selected_rate_set else None,
        rate_set_version=selected_rate_set.version if selected_rate_set else None,
        rate_status=resolved_rate_status,
        rate_snapshot=rate_snapshot,
    )
    db.add(run)
    db.flush()

    # Query all active employees
    employees = db.scalars(
        select(Employee)
        .where(
            Employee.company_id == company,
            Employee.active.is_(True),
            or_(Employee.hire_date.is_(None), Employee.hire_date <= contract_date),
        )
        .order_by(Employee.employee_code)
    ).all()

    days_in_month = _month_days(year, month)

    total_gross = Decimal("0")
    total_employee_insurance = Decimal("0")
    total_employer_insurance = Decimal("0")
    total_tax = Decimal("0")
    total_other_deductions = Decimal("0")
    total_net = Decimal("0")

    for emp in employees:
        # Find active contract
        contract = db.scalar(
            select(EmployeeContract)
            .where(
                EmployeeContract.company_id == company,
                EmployeeContract.employee_id == emp.id,
                EmployeeContract.status == "active",
                EmployeeContract.start_date <= contract_date,
                or_(EmployeeContract.end_date.is_(None), EmployeeContract.end_date >= contract_date),
            )
            .order_by(EmployeeContract.start_date.desc())
            .limit(1)
        )

        require(
            contract is not None,
            "payroll_contract_missing",
            f"کارمند {emp.employee_code} در تاریخ محاسبه قرارداد معتبر ندارد.",
            409,
        )
        emp_dict = serialize_employee(emp)
        contract_dict = serialize_contract(contract)
        month_end = next_month - timedelta(days=1)
        eff_start = max(month_start, contract.start_date, emp.hire_date or month_start)
        eff_end = min(month_end, contract.end_date or month_end)
        active_days = max(0, (eff_end - eff_start).days + 1)
        timesheet = {"work_days": active_days}

        calc = calculate_slip(
            emp_dict,
            contract_dict,
            timesheet,
            days_in_month=days_in_month,
            year=year,
            custom_rates=period.payroll_rates,
            rate_set=rate_snapshot,
        )

        slip = PayrollSlip(
            company_id=company,
            payroll_run_id=run.id,
            employee_id=emp.id,
            contract_id=contract.id if contract else None,
            work_days=canonical_money(timesheet["work_days"]),
            work_hours="0",
            overtime_hours="0",
            absence_days="0",
            paid_leave_days="0",
            unpaid_leave_days="0",
            advance_payment="0",
            loan_installment="0",
            other_deductions="0",
            bonus_amount="0",
            base_pay=calc["base_pay"],
            housing_pay=calc["housing_pay"],
            grocery_pay=calc["grocery_pay"],
            marital_pay=calc["marital_pay"],
            child_pay=calc["child_pay"],
            tenure_pay=calc["tenure_pay"],
            overtime_pay=calc["overtime_pay"],
            gross_pay=calc["gross_pay"],
            insured_earnings=calc["insured_earnings"],
            taxable_earnings=calc["taxable_earnings"],
            employee_insurance=calc["employee_insurance"],
            employer_insurance=calc["employer_insurance"],
            payroll_tax=calc["payroll_tax"],
            total_deductions=calc["total_deductions"],
            net_pay=calc["net_pay"],
            status="unpaid",
            attendance_status="prorated_needs_review"
            if active_days < days_in_month
            else "full_month_default",
            applied_exemptions=calc["applied_exemptions"],
            contract_snapshot=contract_dict,
            calculation_meta={
                "rate_table_year": calc["rate_table_year"],
                "rate_status": calc["rate_status"],
                "days_in_month": days_in_month,
                "active_days": active_days,
            },
        )
        db.add(slip)
        db.flush()
        sync_slip_loans(db, company, run, slip)
        if any(d(getattr(slip, field)) > 0 for field in KIND_FIELD.values()):
            _recalculate_slip(db, company, run, slip, verify_attendance=False)
            db.flush()
        calc = {
            key: getattr(slip, key)
            for key in (
                "gross_pay",
                "employee_insurance",
                "employer_insurance",
                "payroll_tax",
                "total_deductions",
                "net_pay",
            )
        }

        total_gross += d(calc["gross_pay"])
        total_employee_insurance += d(calc["employee_insurance"])
        total_employer_insurance += d(calc["employer_insurance"])
        total_tax += d(calc["payroll_tax"])
        total_other_deductions += (
            d(calc["total_deductions"]) - d(calc["employee_insurance"]) - d(calc["payroll_tax"])
        )
        total_net += d(calc["net_pay"])

    run.total_gross = canonical_money(total_gross)
    run.total_employee_insurance = canonical_money(total_employee_insurance)
    run.total_employer_insurance = canonical_money(total_employer_insurance)
    run.total_tax = canonical_money(total_tax)
    run.total_other_deductions = canonical_money(total_other_deductions)
    run.total_net = canonical_money(total_net)
    run.status = "calculated"
    db.flush()

    audit(
        db, company, user.id, "payroll_run.created", run.id, {"title": run.title, "total_net": run.total_net}
    )
    return serialize_run(run)


def list_payroll_runs(
    db: Session,
    company: str,
    user: m.User,
    period_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    stmt = select(PayrollRun).where(PayrollRun.company_id == company)
    if period_id:
        stmt = stmt.where(PayrollRun.period_id == period_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    runs = db.scalars(
        stmt.order_by(PayrollRun.year.desc(), PayrollRun.month.desc()).offset(offset).limit(limit)
    ).all()
    run_ids = [r.id for r in runs]
    counts: dict[str, int] = {}
    if run_ids:
        count_rows = db.execute(
            select(PayrollSlip.payroll_run_id, func.count(PayrollSlip.id))
            .where(PayrollSlip.company_id == company, PayrollSlip.payroll_run_id.in_(run_ids))
            .group_by(PayrollSlip.payroll_run_id)
        ).all()
        counts = {rid: int(cnt) for rid, cnt in count_rows}
    return {"items": [serialize_run(r, slips_count=counts.get(r.id, 0)) for r in runs], "total": total}


def get_payroll_run(db: Session, company: str, run_id: str, user: m.User | None = None) -> dict[str, Any]:
    if user is not None:
        require_payroll_access(db, company, user)
    run = get_entity(db, PayrollRun, company, run_id)
    stmt = (
        select(PayrollSlip, Employee)
        .join(Employee, PayrollSlip.employee_id == Employee.id)
        .where(PayrollSlip.company_id == company, PayrollSlip.payroll_run_id == run_id)
        .order_by(Employee.employee_code.asc())
    )
    rows = db.execute(stmt).all()
    slips = [serialize_slip(s, emp) for s, emp in rows]
    res = serialize_run(run, slips_count=len(slips))
    res["slips"] = slips
    return res


def update_slip_timesheet(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
    slip_id: str,
    timesheet_data: dict[str, Any],
) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ویرایش کارکرد ندارید.", 403)
    run = get_entity(db, PayrollRun, company, run_id)
    _require_editable_run(db, company, run)

    slip = get_entity(db, PayrollSlip, company, slip_id)
    require(
        slip.payroll_run_id == run.id
        and timesheet_data.get("employee_id", slip.employee_id) == slip.employee_id,
        "not_found",
        "فیش در این لیست حقوق پیدا نشد.",
        404,
    )
    emp = get_entity(db, Employee, company, slip.employee_id)

    # Update timesheet fields
    for field in (
        "work_days",
        "work_hours",
        "overtime_hours",
        "absence_days",
        "paid_leave_days",
        "unpaid_leave_days",
        "advance_payment",
        "loan_installment",
        "other_deductions",
        "bonus_amount",
        "night_work_hours",
        "holiday_work_hours",
        "absence_hours",
    ):
        if field in timesheet_data and timesheet_data[field] is not None:
            setattr(slip, field, canonical_money(timesheet_data[field]))
    if timesheet_data.get("shift_type") is not None:
        slip.shift_type = timesheet_data["shift_type"]
    if "project_allocations" in timesheet_data and timesheet_data["project_allocations"] is not None:
        slip.project_allocations = _normalize_slip_project_allocations(
            db, company, timesheet_data["project_allocations"]
        )

    # Loan/advance fields are managed by reservations; then re-calculate.
    sync_slip_loans(db, company, run, slip, timesheet_data)
    _recalculate_slip(db, company, run, slip)

    slip.version += 1
    db.flush()

    # Recalculate run totals
    _refresh_run_totals(db, company, run)
    return serialize_slip(slip, emp)


def batch_update_timesheets(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
    slips_data: list[dict[str, Any]],
) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ویرایش کارکرد ندارید.", 403)
    run = get_entity(db, PayrollRun, company, run_id)
    _require_editable_run(db, company, run)

    for item in slips_data:
        emp_id = item["employee_id"]
        slip = db.scalar(
            select(PayrollSlip).where(
                PayrollSlip.company_id == company,
                PayrollSlip.payroll_run_id == run_id,
                PayrollSlip.employee_id == emp_id,
            )
        )
        require(slip is not None, "not_found", "فیش در این لیست حقوق پیدا نشد.", 404)

        for field in (
            "work_days",
            "work_hours",
            "overtime_hours",
            "absence_days",
            "paid_leave_days",
            "unpaid_leave_days",
            "advance_payment",
            "loan_installment",
            "other_deductions",
            "bonus_amount",
        ):
            if field in item and item[field] is not None:
                setattr(slip, field, canonical_money(item[field]))
        if "project_allocations" in item and item["project_allocations"] is not None:
            slip.project_allocations = _normalize_slip_project_allocations(
                db, company, item["project_allocations"]
            )

        sync_slip_loans(db, company, run, slip, item)
        _recalculate_slip(db, company, run, slip)
        slip.version += 1

    db.flush()
    _refresh_run_totals(db, company, run)
    return get_payroll_run(db, company, run_id)


def _recalculate_slip(
    db: Session, company: str, run: PayrollRun, slip: PayrollSlip, *, verify_attendance: bool = True
) -> None:
    """Recompute a slip from its current inputs using the run's (refreshed) rates."""
    emp = get_entity(db, Employee, company, slip.employee_id)
    con = get_entity(db, EmployeeContract, company, slip.contract_id) if slip.contract_id else None
    days_in_month = _month_days(run.year, run.month)
    period = db.get(m.Period, run.period_id)
    active_rate_snapshot = run.rate_snapshot
    if run.rate_status == "unverified_period_rates" and not (period and period.payroll_rates):
        latest_rs = select_rate_set_for_date(db, company, run.calculation_date, jalali_year=run.year)
        if latest_rs is not None:
            active_rate_snapshot = rate_set_to_snapshot(latest_rs)
            run.rate_set_id = latest_rs.id
            run.rate_set_version = latest_rs.version
            run.rate_snapshot = active_rate_snapshot
    calc = calculate_slip(
        serialize_employee(emp),
        serialize_contract(con) if con else None,
        _slip_timesheet_dict(slip),
        days_in_month=days_in_month,
        year=run.year,
        custom_rates=period.payroll_rates if period else None,
        rate_set=active_rate_snapshot,
    )
    run.rate_status = calc["rate_status"]
    for k, v in calc.items():
        if k == "applied_exemptions":
            slip.applied_exemptions = v
        elif hasattr(slip, k):
            setattr(slip, k, v)
    if verify_attendance:
        slip.attendance_status = "verified"
    slip.calculation_meta = {
        **(slip.calculation_meta or {}),
        "rate_table_year": calc["rate_table_year"],
        "rate_status": calc["rate_status"],
        "days_in_month": days_in_month,
    }


def resync_slip_loan_fields(
    db: Session, company: str, run: PayrollRun, slip: PayrollSlip, kinds: set[str]
) -> None:
    """Reset managed loan fields of the given kinds, re-reserve, recalculate and refresh totals."""
    for kind in kinds:
        setattr(slip, KIND_FIELD[kind], canonical_money(Decimal("0")))
    sync_slip_loans(db, company, run, slip)
    _recalculate_slip(db, company, run, slip, verify_attendance=False)
    slip.version += 1
    db.flush()
    _refresh_run_totals(db, company, run)


def _refresh_run_totals(db: Session, company: str, run: PayrollRun) -> None:
    slips = db.scalars(
        select(PayrollSlip).where(
            PayrollSlip.company_id == company,
            PayrollSlip.payroll_run_id == run.id,
        )
    ).all()

    total_gross = sum((d(s.gross_pay) for s in slips), Decimal("0"))
    total_employee_insurance = sum((d(s.employee_insurance) for s in slips), Decimal("0"))
    total_employer_insurance = sum((d(s.employer_insurance) for s in slips), Decimal("0"))
    total_tax = sum((d(s.payroll_tax) for s in slips), Decimal("0"))
    total_net = sum((d(s.net_pay) for s in slips), Decimal("0"))
    total_other = total_gross - (total_net + total_employee_insurance + total_tax)

    run.total_gross = canonical_money(total_gross)
    run.total_employee_insurance = canonical_money(total_employee_insurance)
    run.total_employer_insurance = canonical_money(total_employer_insurance)
    run.total_tax = canonical_money(total_tax)
    run.total_other_deductions = canonical_money(max(Decimal("0"), total_other))
    run.total_net = canonical_money(total_net)
    run.version += 1
    db.flush()


def _require_editable_run(db: Session, company: str, run: PayrollRun) -> None:
    require_open_period(db, company, run.period_id)
    require(run.status != "posted", "run_already_posted", "لیست حقوق ثبت نهایی شده است.", 409)
    legacy_reference = f"payroll-run-{run.year}-{run.month:02d}-{run.id[:8]}"
    existing = db.scalar(
        select(Draft.id)
        .join(OperationDraft, Draft.id == OperationDraft.draft_id)
        .where(
            Draft.company_id == company,
            Draft.state.in_(("draft", "posted")),
            OperationDraft.company_id == company,
            OperationDraft.kind == "payroll",
            or_(
                OperationDraft.payload["payroll_run_id"].as_string() == run.id,
                OperationDraft.source_reference == legacy_reference,
            ),
        )
        .limit(1)
    )
    require(
        not existing,
        "payroll_draft_exists",
        "برای این لیست سند وجود دارد. پیش‌نویس باز را ابتدا کنار بگذارید.",
        409,
    )


def payroll_run_for_draft(db: Session, company: str, draft: Draft) -> PayrollRun | None:
    operation = db.scalar(
        select(OperationDraft).where(
            OperationDraft.company_id == company,
            OperationDraft.draft_id == draft.id,
            OperationDraft.kind == "payroll",
        )
    )
    if not operation:
        return None
    run_id = operation.payload.get("payroll_run_id")
    if run_id:
        return get_entity(db, PayrollRun, company, run_id)
    if operation.source_reference.startswith("payroll-run-"):
        candidates = db.scalars(
            select(PayrollRun).where(
                PayrollRun.company_id == company, PayrollRun.period_id == draft.period_id
            )
        )
        for run in candidates:
            if operation.source_reference == f"payroll-run-{run.year}-{run.month:02d}-{run.id[:8]}":
                return run
    return None


def payroll_posting_evidence(db: Session, company: str, draft: Draft) -> dict | None:
    from .operation_service import build

    run = payroll_run_for_draft(db, company, draft)
    if not run:
        return None
    operation = db.scalar(
        select(OperationDraft).where(
            OperationDraft.company_id == company, OperationDraft.draft_id == draft.id
        )
    )
    stored = operation.payload
    # Compare only the financial identity of each line; descriptive keys such as
    # per-employee line descriptions must not invalidate an unchanged draft.
    keys = ("account_id", "party_id", "debit", "credit")
    lines = [{key: line.get(key) for key in keys} for line in draft.lines]
    expected_lines = [{key: line.get(key) for key in keys} for line in build(stored)]
    require(
        run.status == "approved"
        and stored.get("payroll_run_version") == run.version
        and run.period_id == draft.period_id
        and run.calculation_date == draft.date
        and draft.description == stored.get("description")
        and draft.original_unit == stored.get("unit")
        and lines == expected_lines,
        "payroll_draft_changed",
        "پیش‌نویس با نسخهٔ لیست حقوق منطبق نیست. آن را کنار بگذارید و دوباره بسازید.",
        409,
    )
    require(
        run.rate_status != "unverified_period_rates",
        "unverified_period_rates",
        "نرخ‌های حقوق این دوره هنوز تأیید نشده‌اند و ثبت سند حقوق مجاز نیست.",
        409,
    )
    return {
        "run_id": run.id,
        "run_version": run.version,
        "rate_set_id": run.rate_set_id,
        "rate_set_version": run.rate_set_version,
        "rate_status": run.rate_status,
    }


def create_payroll_operation_draft(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
    accounts: dict[str, str],
    *,
    expected_version: int,
) -> dict[str, Any]:
    """Generates a balanced native operation draft for identifying the monthly payroll liabilities and expenses."""
    from .operation_service import create as create_operation

    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ایجاد سند شناسایی حقوق ندارید.", 403)
    run = get_entity(db, PayrollRun, company, run_id)
    check_version(run, expected_version)
    _require_editable_run(db, company, run)
    require(
        run.rate_status != "unverified_period_rates",
        "unverified_period_rates",
        "نرخ‌های حقوق این دوره هنوز تأیید نشده‌اند. ابتدا نرخ مصوب دوره را در تنظیمات حسابداری تأیید کنید.",
        409,
    )

    amounts = {
        "gross": d(run.total_gross),
        "employee_insurance": d(run.total_employee_insurance),
        "employer_insurance": d(run.total_employer_insurance),
        "payroll_tax": d(run.total_tax),
        "other_deductions": d(run.total_other_deductions),
        "net_pay": d(run.total_net),
    }

    slips = list(
        db.scalars(
            select(PayrollSlip).where(PayrollSlip.company_id == company, PayrollSlip.payroll_run_id == run.id)
        )
    )
    # Accounting-statutory reconciliation check: run totals must match slip sums and balance equation
    slip_emp_ins = sum((d(s.employee_insurance) for s in slips), Decimal(0))
    slip_empr_ins = sum((d(s.employer_insurance) for s in slips), Decimal(0))
    slip_tax = sum((d(s.payroll_tax) for s in slips), Decimal(0))
    slip_gross = sum((d(s.gross_pay) for s in slips), Decimal(0))
    slip_net = sum((d(s.net_pay) for s in slips), Decimal(0))
    require(
        slip_emp_ins == amounts["employee_insurance"]
        and slip_empr_ins == amounts["employer_insurance"]
        and slip_tax == amounts["payroll_tax"]
        and slip_gross == amounts["gross"]
        and slip_net == amounts["net_pay"],
        "payroll_statutory_reconciliation_mismatch",
        "جمع بیمه، مالیات یا حقوق لیست با ریز فیش‌های پرسنل تطابق ندارد. ابتدا لیست را بازمحاسبه کنید.",
        409,
    )
    emp_ids = [s.employee_id for s in slips]
    emp_map = (
        {
            e.id: e
            for e in db.scalars(
                select(Employee).where(Employee.company_id == company, Employee.id.in_(emp_ids))
            )
        }
        if emp_ids
        else {}
    )
    employee_payables = [
        {
            "party_id": (emp_map[s.employee_id].counterparty_id or emp_map[s.employee_id].employee_code)
            if s.employee_id in emp_map
            else s.employee_id,
            "name": f"{emp_map[s.employee_id].first_name} {emp_map[s.employee_id].last_name}"
            if s.employee_id in emp_map
            else s.employee_id,
            "amount": s.net_pay,
        }
        for s in slips
        if d(s.net_pay) > 0
    ]

    op_data = {
        "kind": "payroll",
        "source_reference": f"payroll-run-{run.id}-v{run.version}",
        "payroll_run_id": run.id,
        "payroll_run_version": run.version + 1,
        "period_id": run.period_id,
        "date": run.calculation_date,
        "party_id": "پرسنل و کارکنان",
        "description": f"شناسایی حقوق و دستمزد {run.title}",
        "unit": "IRR",
        "amounts": amounts,
        "accounts": accounts,
        "employee_payables": employee_payables,
    }

    res = create_operation(db, company, user, op_data)
    run.status = "approved"
    run.version += 1
    db.flush()
    audit(
        db, company, user.id, "payroll_run.draft_created", run.id, {"operation_id": res.get("operation_id")}
    )
    return {"run": serialize_run(run), "operation": res}


# --- Statutory End-of-Service & Settlement ---


def get_employee_settlement(
    db: Session,
    company: str,
    user: m.User,
    employee_id: str,
    calculation_date: date | None = None,
    used_leave_days: Decimal = Decimal(0),
) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    emp = get_entity(db, Employee, company, employee_id)
    as_of = calculation_date or date.today()

    contract = db.scalar(
        select(EmployeeContract)
        .where(
            EmployeeContract.company_id == company,
            EmployeeContract.employee_id == employee_id,
        )
        .order_by(EmployeeContract.start_date.desc())
        .limit(1)
    )

    base_salary = d(contract.base_salary) if contract else Decimal(0)
    eos_year = jdatetime.date.fromgregorian(date=as_of).year
    rate_set = select_rate_set_for_date(db, company, as_of, jalali_year=eos_year)
    calc = calculate_end_of_service(
        base_salary=base_salary,
        hire_date=emp.hire_date,
        calculation_date=as_of,
        used_leave_days=used_leave_days,
        rate_set=rate_set_to_snapshot(rate_set) if rate_set else None,
    )

    return {
        "employee": serialize_employee(emp),
        "contract": serialize_contract(contract) if contract else None,
        "calculation_date": str(as_of),
        "settlement": calc,
    }


SETTLEMENT_COMPONENTS = {
    "eydi_amount": "عیدی",
    "sanavat_amount": "سنوات",
    "leave_settlement_amount": "بازخرید مرخصی",
}


def create_employee_settlement_draft(
    db: Session,
    company: str,
    user: m.User,
    employee_id: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Draft (never post) the end-of-service settlement: eydi, sanavat and unused leave as employee payable."""
    from .operation_service import create as create_operation

    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ایجاد پیشنویس تسویه حساب کارمند ندارید.", 403)
    emp = get_entity(db, Employee, company, employee_id)
    require(
        emp.hire_date is not None, "employee_hire_date_missing", "تاریخ استخدام کارمند ثبت نشده است.", 409
    )
    result = get_employee_settlement(
        db,
        company,
        user,
        employee_id,
        calculation_date=data["date"],
        used_leave_days=Decimal(data.get("used_leave_days") or "0"),
    )
    require(
        result["contract"] is not None,
        "employee_contract_missing",
        "برای این کارمند قراردادی ثبت نشده است.",
        409,
    )
    calc = result["settlement"]
    parts = {key: d(calc.get(key)) for key in SETTLEMENT_COMPONENTS}
    include = [key for key in (data.get("components") or list(SETTLEMENT_COMPONENTS)) if parts[key] > 0]
    total = sum((parts[key] for key in include), Decimal(0))
    require(total > 0, "zero_settlement", "مبلغ قابل تسویه برای اقلام انتخابشده صفر است.", 409)

    name = f"{emp.first_name} {emp.last_name}"
    label = "، ".join(SETTLEMENT_COMPONENTS[key] for key in include)
    op_data = {
        "kind": "payroll_settlement",
        "source_reference": f"payroll-settle-{emp.id[:8]}-{m.uid()[:6]}",
        "employee_id": emp.id,
        "period_id": data["period_id"],
        "date": data["date"],
        "party_id": emp.counterparty_id or emp.employee_code,
        "description": data.get("description") or f"تسویه حساب پایان کار {name} ({label})",
        "unit": "IRR",
        "amounts": {"amount": canonical_money(total)},
        "accounts": {
            "settlement_expense": data["settlement_expense_account_id"],
            "payroll_payable": data["payroll_payable_account_id"],
        },
        "settlement_breakdown": {key: canonical_money(parts[key]) for key in include},
    }
    res = create_operation(db, company, user, op_data)
    audit(
        db,
        company,
        user.id,
        "employee.settlement_draft_created",
        emp.id,
        {"operation_id": res.get("operation_id"), "amount": canonical_money(total), "components": include},
    )
    return {
        "employee_id": emp.id,
        "calculation_date": str(data["date"]),
        "components": {key: canonical_money(parts[key]) for key in include},
        "amount": canonical_money(total),
        "settlement": calc,
        "operation": res,
    }


def calculate_run_accrual(
    db: Session, company: str, run: PayrollRun, *, include_leave: bool
) -> dict[str, Any]:
    """Per-slip monthly eydi/sanavat(/leave) provision from the run's frozen contract and rate snapshots."""
    rates, _, _ = resolve_payroll_rates(
        run.year, rate_set=run.rate_snapshot if isinstance(run.rate_snapshot, dict) else None
    )
    min_wage_monthly = d(rates["daily_min_wage"]) * Decimal(30)
    eydi_floor, eydi_ceiling = Decimal(2) * min_wage_monthly, Decimal(3) * min_wage_monthly
    rows = db.execute(
        select(PayrollSlip, Employee)
        .join(
            Employee,
            (Employee.company_id == PayrollSlip.company_id) & (Employee.id == PayrollSlip.employee_id),
        )
        .where(PayrollSlip.company_id == company, PayrollSlip.payroll_run_id == run.id)
    ).all()
    items: list[dict[str, Any]] = []
    totals = {"eydi": Decimal(0), "sanavat": Decimal(0), "leave": Decimal(0)}
    for slip, emp in rows:
        snap = slip.contract_snapshot or {}
        salary = max(Decimal(0), d(snap.get("base_salary")))
        days = max(Decimal(0), d(slip.work_days))
        if salary <= 0 or days <= 0:
            continue
        full_year_eydi = min(max(Decimal(2) * salary, eydi_floor), eydi_ceiling)
        eydi = round_irr(full_year_eydi * days / Decimal(365))
        sanavat = round_irr(salary * days / Decimal(365))
        leave = (
            round_irr(Decimal("2.5") * (salary / Decimal(30)) * days / Decimal(30))
            if include_leave
            else Decimal(0)
        )
        totals["eydi"] += eydi
        totals["sanavat"] += sanavat
        totals["leave"] += leave
        items.append(
            {
                "slip_id": slip.id,
                "employee_id": emp.id,
                "name": f"{emp.first_name} {emp.last_name}",
                "party_id": emp.counterparty_id or emp.employee_code,
                "work_days": str(days),
                "base_salary": canonical_money(salary),
                "eydi": canonical_money(eydi),
                "sanavat": canonical_money(sanavat),
                "leave": canonical_money(leave),
                "total": canonical_money(eydi + sanavat + leave),
            }
        )
    total = totals["eydi"] + totals["sanavat"] + totals["leave"]
    return {
        "items": items,
        "totals": {key: canonical_money(value) for key, value in totals.items()},
        "total": canonical_money(total),
        "min_wage_monthly": canonical_money(min_wage_monthly),
        "rate_status": run.rate_status,
    }


def get_payroll_accrual_preview(
    db: Session, company: str, user: m.User, run_id: str, *, include_leave: bool = False
) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    run = get_entity(db, PayrollRun, company, run_id)
    return {"run_id": run.id} | calculate_run_accrual(db, company, run, include_leave=include_leave)


def _existing_accrual_draft(db: Session, company: str, run_id: str) -> OperationDraft | None:
    for op in db.scalars(
        select(OperationDraft).where(
            OperationDraft.company_id == company, OperationDraft.kind == "payroll_accrual"
        )
    ):
        if (op.payload or {}).get("payroll_run_id") != run_id:
            continue
        if _draft_state(db, op) not in DEAD_DRAFT_STATES:
            return op
    return None


DEAD_DRAFT_STATES = frozenset({"discarded", "deleted", "rejected", "cancelled", "reversed"})


def _draft_state(db: Session, op: OperationDraft) -> str | None:
    draft = db.get(Draft, op.draft_id) if op.draft_id else None
    return getattr(draft, "state", None) if draft is not None else None


def _settlement_payments(db: Session, company: str, settlement_op_id: str) -> list[OperationDraft]:
    return [
        op
        for op in db.scalars(
            select(OperationDraft).where(
                OperationDraft.company_id == company, OperationDraft.kind == "payroll_payment"
            )
        )
        if (op.payload or {}).get("settlement_operation_id") == settlement_op_id
        and _draft_state(db, op) not in DEAD_DRAFT_STATES
    ]


def list_employee_settlements(db: Session, company: str, user: m.User, employee_id: str) -> dict[str, Any]:
    """End-of-service settlement drafts of one employee with their posting and payment state."""
    require_payroll_access(db, company, user)
    emp = get_entity(db, Employee, company, employee_id)
    items: list[dict[str, Any]] = []
    for op in db.scalars(
        select(OperationDraft)
        .where(OperationDraft.company_id == company, OperationDraft.kind == "payroll_settlement")
        .order_by(OperationDraft.created_at.desc())
    ):
        payload = op.payload or {}
        if payload.get("employee_id") != emp.id:
            continue
        state = _draft_state(db, op)
        if state in DEAD_DRAFT_STATES:
            continue
        payments = _settlement_payments(db, company, op.id)
        payment_states = [_draft_state(db, p) for p in payments]
        items.append(
            {
                "operation_id": op.id,
                "draft_id": op.draft_id,
                "date": str(payload.get("date") or ""),
                "amount": (payload.get("amounts") or {}).get("amount", "0"),
                "breakdown": payload.get("settlement_breakdown") or {},
                "description": payload.get("description") or "",
                "draft_state": state,
                "payment_state": "paid"
                if "posted" in payment_states
                else ("payment_draft" if payment_states else "unpaid"),
                "payment_operation_ids": [p.id for p in payments],
            }
        )
    return {"employee_id": emp.id, "items": items}


def create_settlement_payment_draft(
    db: Session, company: str, user: m.User, employee_id: str, operation_id: str, data: dict[str, Any]
) -> dict[str, Any]:
    """Draft (never post) the bank payment of a posted end-of-service settlement; one live payment per settlement."""
    from .operation_service import create as create_operation

    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ایجاد پیشنویس پرداخت تسویه ندارید.", 403)
    emp = get_entity(db, Employee, company, employee_id)
    op = get_entity(db, OperationDraft, company, operation_id)
    payload = op.payload or {}
    require(
        op.kind == "payroll_settlement" and payload.get("employee_id") == emp.id,
        "not_found",
        "سند تسویه این کارمند پیدا نشد.",
        404,
    )
    require(
        _draft_state(db, op) == "posted",
        "settlement_not_posted",
        "ابتدا سند تسویه حساب باید ثبت نهایی شده باشد.",
        409,
    )
    require(
        not _settlement_payments(db, company, op.id),
        "settlement_payment_exists",
        "برای این تسویه حساب قبلاً پیشنویس پرداخت ایجاد شده است.",
        409,
    )
    amount = (payload.get("amounts") or {}).get("amount", "0")
    require(d(amount) > 0, "zero_settlement", "مبلغ تسویه صفر است.", 409)
    name = f"{emp.first_name} {emp.last_name}"
    op_data = {
        "kind": "payroll_payment",
        "source_reference": f"payroll-settle-pay-{op.id[:8]}",
        "settlement_operation_id": op.id,
        "employee_id": emp.id,
        "period_id": data["period_id"],
        "date": data["date"],
        "party_id": emp.counterparty_id or emp.employee_code,
        "description": data.get("description") or f"پرداخت تسویه حساب پایان کار {name}",
        "unit": "IRR",
        "amounts": {"amount": amount},
        "accounts": {
            "payroll_payable": data["payroll_payable_account_id"],
            "bank_a": data["bank_account_id"],
        },
    }
    res = create_operation(db, company, user, op_data)
    audit(
        db,
        company,
        user.id,
        "employee.settlement_payment_draft_created",
        emp.id,
        {"settlement_operation_id": op.id, "operation_id": res.get("operation_id"), "amount": amount},
    )
    return {"employee_id": emp.id, "settlement_operation_id": op.id, "amount": amount, "operation": res}


def create_payroll_accrual_draft(
    db: Session, company: str, user: m.User, run_id: str, data: dict[str, Any]
) -> dict[str, Any]:
    """Draft (never post) the monthly provision of eydi, sanavat and optionally leave for one payroll run."""
    from .operation_service import create as create_operation

    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(
        ability["can_prepare"], "permission_denied", "اجازه ایجاد پیشنویس ذخیره مزایای پایان کار ندارید.", 403
    )
    run = get_entity(db, PayrollRun, company, run_id)
    require(
        run.status in ("approved", "posted"),
        "payroll_run_not_ready",
        "ابتدا پیشنویس سند شناسایی این لیست حقوق را ایجاد کنید.",
        409,
    )
    require(
        run.rate_status != "unverified_period_rates",
        "unverified_period_rates",
        "نرخهای حقوق این دوره هنوز تأیید نشدهاند.",
        409,
    )
    require(
        _existing_accrual_draft(db, company, run.id) is None,
        "payroll_accrual_exists",
        "برای این لیست حقوق قبلاً سند ذخیره عیدی و سنوات ایجاد شده است.",
        409,
    )
    calc = calculate_run_accrual(db, company, run, include_leave=bool(data.get("include_leave")))
    require(d(calc["total"]) > 0, "zero_accrual", "مبلغ ذخیره برای این لیست صفر است.", 409)
    parts = ["عیدی", "سنوات"] + (["مرخصی"] if data.get("include_leave") else [])
    op_data = {
        "kind": "payroll_accrual",
        "source_reference": f"payroll-accrual-{run.id[:8]}",
        "payroll_run_id": run.id,
        "period_id": run.period_id,
        "date": data.get("date") or run.calculation_date,
        "party_id": "پرسنل و کارکنان",
        "description": data.get("description") or f"ذخیره {'، '.join(parts)} {run.title}",
        "unit": "IRR",
        "amounts": {"amount": calc["total"]},
        "accounts": {
            "settlement_expense": data["settlement_expense_account_id"],
            "benefits_provision": data["benefits_provision_account_id"],
        },
        "accrual_breakdown": calc["totals"],
        "accrual_items": calc["items"],
    }
    res = create_operation(db, company, user, op_data)
    audit(
        db,
        company,
        user.id,
        "payroll_run.accrual_draft_created",
        run.id,
        {"operation_id": res.get("operation_id"), "amount": calc["total"]},
    )
    return {"run_id": run.id, **calc, "operation": res}


def create_payroll_payment_draft(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Prepare a balanced payroll settlement draft linked to specific unpaid slips (effect only on human post)."""
    from .operation_service import create as create_operation

    require_payroll_access(db, company, user, write=True)
    ability = capabilities(db, company, user)
    require(ability["can_prepare"], "permission_denied", "اجازه ایجاد پیش‌نویس پرداخت حقوق ندارید.", 403)
    run = get_entity(db, PayrollRun, company, run_id)
    check_version(run, data["expected_version"])
    require(
        run.status == "posted",
        "payroll_run_not_posted",
        "ابتدا سند شناسایی لیست حقوق باید ثبت نهایی شده باشد.",
        409,
    )

    stmt = select(PayrollSlip).where(
        PayrollSlip.company_id == company,
        PayrollSlip.payroll_run_id == run.id,
        PayrollSlip.status == "unpaid",
    )
    if data.get("slip_ids"):
        stmt = stmt.where(PayrollSlip.id.in_(data["slip_ids"]))
    slips = list(db.scalars(stmt))
    require(bool(slips), "no_unpaid_slips", "فیش پرداخت‌نشدهٔ معتبری برای پرداخت یافت نشد.", 409)
    total_pay = sum((d(s.net_pay) for s in slips), Decimal("0"))
    require(total_pay > 0, "zero_payroll_payment", "جمع قابل پرداخت صفر است.", 409)
    emp_ids = [s.employee_id for s in slips]
    emp_map = (
        {
            e.id: e
            for e in db.scalars(
                select(Employee).where(Employee.company_id == company, Employee.id.in_(emp_ids))
            )
        }
        if emp_ids
        else {}
    )
    employee_payables = [
        {
            "party_id": (emp_map[s.employee_id].counterparty_id or emp_map[s.employee_id].employee_code)
            if s.employee_id in emp_map
            else s.employee_id,
            "name": f"{emp_map[s.employee_id].first_name} {emp_map[s.employee_id].last_name}"
            if s.employee_id in emp_map
            else s.employee_id,
            "amount": s.net_pay,
        }
        for s in slips
        if d(s.net_pay) > 0
    ]

    op_data = {
        "kind": "payroll_payment",
        "source_reference": f"payroll-pay-{run.id[:8]}-{m.uid()[:6]}",
        "payroll_run_id": run.id,
        "slip_ids": [s.id for s in slips],
        "period_id": run.period_id,
        "date": data["date"],
        "party_id": "پرسنل و کارکنان",
        "description": data.get("description") or f"پرداخت حقوق {run.title}",
        "unit": "IRR",
        "amounts": {"amount": canonical_money(total_pay)},
        "accounts": {
            "payroll_payable": data["payroll_payable_account_id"],
            "bank_a": data["bank_account_id"],
        },
        "employee_payables": employee_payables,
    }
    res = create_operation(db, company, user, op_data)
    audit(
        db,
        company,
        user.id,
        "payroll_run.payment_draft_created",
        run.id,
        {"operation_id": res["operation_id"]},
    )
    return {
        "run_id": run.id,
        "slip_ids": [s.id for s in slips],
        "amount": canonical_money(total_pay),
        "operation": res,
    }


def on_payroll_payment_posted(
    db: Session, company: str, user: m.User, draft: Draft, journal: NativeJournal
) -> None:
    """Mark selected payroll slips paid only upon explicit human journal posting."""
    op = db.scalar(
        select(OperationDraft).where(
            OperationDraft.company_id == company,
            OperationDraft.draft_id == draft.id,
            OperationDraft.kind == "payroll_payment",
        )
    )
    if op is None:
        return
    slip_ids = op.payload.get("slip_ids") or []
    if not slip_ids:
        return
    for slip in db.scalars(
        select(PayrollSlip).where(
            PayrollSlip.company_id == company,
            PayrollSlip.id.in_(slip_ids),
            PayrollSlip.status == "unpaid",
        )
    ):
        slip.status = "paid"
        slip.payment_journal_id = journal.id
        slip.version += 1
    db.flush()


# --- Statutory Insurance & Tax Diskettes ---


def _prepare_insurance_disk_payload(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
) -> tuple[PayrollRun, dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    require_payroll_access(db, company, user)
    run = get_entity(db, PayrollRun, company, run_id)

    stmt = (
        select(PayrollSlip, Employee, EmployeeContract)
        .join(Employee, PayrollSlip.employee_id == Employee.id)
        .outerjoin(EmployeeContract, PayrollSlip.contract_id == EmployeeContract.id)
        .where(PayrollSlip.company_id == company, PayrollSlip.payroll_run_id == run_id)
        .order_by(Employee.employee_code.asc())
    )
    rows = db.execute(stmt).all()

    workshop = None
    for _slip, _emp, con in rows:
        if con and con.workshop_id:
            workshop = db.get(CompanyPayrollWorkshop, con.workshop_id)
            if workshop and workshop.company_id == company and workshop.active:
                break
            workshop = None
    if workshop is None:
        workshop = db.scalar(
            select(CompanyPayrollWorkshop)
            .where(CompanyPayrollWorkshop.company_id == company, CompanyPayrollWorkshop.active.is_(True))
            .order_by(CompanyPayrollWorkshop.created_at.desc())
            .limit(1)
        )
    require(
        workshop is not None and bool(workshop.workshop_code) and set(workshop.workshop_code) != {"0"},
        "payroll_workshop_missing",
        "برای تهیه خروجی بیمه، کارگاه فعال با کد کارگاه واقعی ثبت کنید.",
        409,
    )
    workshop_code = workshop.workshop_code
    employer_name = workshop.employer_name

    year_short = int(str(run.year)[-2:]) if len(str(run.year)) == 4 else int(run.year)
    year_str = f"{year_short:02d}"
    month_str = f"{run.month:02d}"

    total_insured = 0
    total_days = 0
    total_daily_wage = Decimal(0)
    total_monthly_wage = Decimal(0)
    total_monthly_benefits = Decimal(0)
    total_insured_wage = Decimal(0)
    total_gross_all = Decimal(0)
    total_emp_share = Decimal(0)
    total_empr_20pct = Decimal(0)
    total_unemp_3pct = Decimal(0)
    total_empr_share = Decimal(0)
    total_tenure = Decimal(0)
    total_marital = Decimal(0)

    wor_lines = []
    wor_records = []
    ui_rows = []

    for idx, (slip, emp, con) in enumerate(rows, start=1):
        emp_share = d(slip.employee_insurance)
        empr_share = d(slip.employer_insurance)
        insured_earn = d(slip.insured_earnings)
        days = int(d(slip.work_days))
        base_pay = d(slip.base_pay)
        gross_pay = d(slip.gross_pay)
        daily_wage = round_irr(base_pay / Decimal(days)) if days > 0 else Decimal(0)
        monthly_benefits = max(Decimal(0), insured_earn - base_pay)

        # Split employer share into 20% employer + 3% unemployment (0% unemployment for foreign/retired)
        if emp.is_foreign_national or emp.is_retired or empr_share == Decimal(0):
            empr_20 = empr_share
            unemp_3 = Decimal(0)
        else:
            empr_20 = round_irr(insured_earn * Decimal("0.20"))
            unemp_3 = max(Decimal(0), empr_share - empr_20)

        nat_id = (emp.national_id or "").strip()
        insurance_num = (emp.insurance_number or "").strip()
        require(
            bool(nat_id) and set(nat_id) != {"0"},
            "payroll_employee_identity_missing",
            f"کد ملی واقعی کارمند {emp.employee_code} برای خروجی بیمه ثبت نشده است.",
            409,
        )
        if con is None or con.is_insured:
            require(
                bool(insurance_num) and set(insurance_num) != {"0"},
                "payroll_employee_identity_missing",
                f"شماره بیمه واقعی کارمند {emp.employee_code} برای خروجی بیمه ثبت نشده است.",
                409,
            )

        total_insured += 1
        total_days += days
        total_daily_wage += daily_wage
        total_monthly_wage += base_pay
        total_monthly_benefits += monthly_benefits
        total_insured_wage += insured_earn
        total_gross_all += gross_pay
        total_emp_share += emp_share
        total_empr_20pct += empr_20
        total_unemp_3pct += unemp_3
        total_empr_share += empr_share
        total_tenure += d(slip.tenure_pay)
        total_marital += d(slip.marital_pay)

        fname = emp.first_name or ""
        lname = emp.last_name or ""
        fath_name = emp.father_name or ""
        job = emp.job_title or "کارشناس"
        bdate = emp.birth_date.strftime("%Y%m%d") if emp.birth_date else ""

        wor_line = (
            f"{idx},{insurance_num},{nat_id},{fname},{lname},{fath_name},{job},"
            f"{days},{slip.base_pay},{slip.grocery_pay},{slip.housing_pay},"
            f"{slip.insured_earnings},{slip.employee_insurance},{slip.employer_insurance}"
        )
        wor_lines.append(wor_line)

        wor_records.append(
            {
                "DSW_ID": workshop_code[:10],
                "DSW_YY": year_short,
                "DSW_MM": run.month,
                "DSW_LISTNO": "01",
                "DSW_REW": insurance_num[:10],
                "DSW_FNAME": fname[:20],
                "DSW_LNAME": lname[:30],
                "DSW_DAD": fath_name[:15],
                "DSW_IDNO": nat_id[:10],
                "DSW_IDPLC": "",
                "DSW_BDATE": bdate[:8],
                "DSW_SEX": "مرد",
                "DSW_NAT": "ایرانی" if emp.identity_type == "national_id" else "غیرایرانی",
                "DSW_OCP": job[:30],
                "DSW_IDD": days,
                "DSW_ROOZ": int(daily_wage),
                "DSW_MAH": int(base_pay),
                "DSW_MAZ": int(monthly_benefits),
                "DSW_MASH": int(insured_earn),
                "DSW_TOTL": int(gross_pay),
                "DSW_BIME": int(emp_share),
                "DSW_KOSO": int(empr_20),
                "DSW_BIC": int(unemp_3),
                "DSW_BIMH": 0,
                "DSW_KIND": 0,
                "DSW_PERNO": (emp.employee_code or "")[:10],
                "DSW_JOB": "",
                "PER_NATCOD": nat_id[:10],
                "DSW_INC": int(d(slip.tenure_pay)),
                "DSW_SPOUSE": int(d(slip.marital_pay)),
            }
        )

        ui_rows.append(
            {
                "row_number": idx,
                "employee_code": emp.employee_code,
                "employee_name": f"{fname} {lname}".strip(),
                "national_id": nat_id,
                "insurance_number": insurance_num,
                "job_title": job,
                "days_worked": days,
                "daily_wage": canonical_money(daily_wage),
                "monthly_wage": canonical_money(base_pay),
                "monthly_benefits": canonical_money(monthly_benefits),
                "insured_earnings": slip.insured_earnings,
                "employee_insurance": slip.employee_insurance,
                "employer_20pct": canonical_money(empr_20),
                "unemployment_3pct": canonical_money(unemp_3),
                "employer_insurance": slip.employer_insurance,
                "total_insurance": canonical_money(emp_share + empr_share),
            }
        )

    kar_record = {
        "DSK_ID": workshop_code[:10],
        "DSK_NAME": employer_name[:30],
        "DSK_FARM": employer_name[:30],
        "DSK_ADRS": (workshop.address or "")[:50],
        "DSK_KIND": 0,
        "DSK_YY": year_short,
        "DSK_MM": run.month,
        "DSK_LISTNO": "01",
        "DSK_DISC": (run.title or "")[:100],
        "DSK_NUM": total_insured,
        "DSK_TDD": total_days,
        "DSK_TROOZ": int(total_daily_wage),
        "DSK_TMAH": int(total_monthly_wage),
        "DSK_TMAZ": int(total_monthly_benefits),
        "DSK_TMASH": int(total_insured_wage),
        "DSK_TTOTL": int(total_gross_all),
        "DSK_TBIME": int(total_emp_share),
        "DSK_TKOSO": int(total_empr_20pct),
        "DSK_BIC": int(total_unemp_3pct),
        "DSK_RATE": 23,
        "DSK_PRATE": 0,
        "DSK_BIMH": 0,
        "MON_PYM": "000",
        "DSK_INC": int(total_tenure),
        "DSK_SPOUSE": int(total_marital),
    }

    kar_line = (
        f"{workshop_code},{employer_name},{year_str},{month_str},01,"
        f"{total_insured},{total_days},{canonical_money(total_insured_wage)},"
        f"{canonical_money(total_emp_share)},{canonical_money(total_empr_share)},"
        f"{canonical_money(total_emp_share + total_empr_share)}"
    )
    dskkar00_content = (
        f"DSK_ID,DSK_NAME,DSK_YY,DSK_MM,DSK_LISTNO,DSK_NUM,DSK_TDD,DSK_TMOT,DSK_TINS,DSK_TNET,DSK_TKAR\n"
        f"{kar_line}"
    )
    dskwor00_content = (
        "DSK_ROW,DSK_NUM,DSK_IDNO,DSK_NAME,DSK_LNAME,DSK_FATH,DSK_OCP,DSK_ROOZ,DSK_RMAH,DSK_BON,DSK_MSK,DSK_MASH,DSK_BIME,DSK_KAR\n"
        + "\n".join(wor_lines)
    )

    rate_status = run.rate_status or "unverified_period_rates"
    rate_table_year = (
        run.rate_snapshot.get("jalali_year") if isinstance(run.rate_snapshot, dict) else run.year
    )
    payload = {
        "run_id": run.id,
        "title": run.title,
        "year": run.year,
        "month": run.month,
        "workshop_code": workshop_code,
        "employer_name": employer_name,
        "rate_table_year": rate_table_year,
        "rate_status": rate_status,
        "calculation_disclaimer": RATE_DISCLAIMER_UNVERIFIED
        if rate_status == "unverified_period_rates"
        else RATE_DISCLAIMER_VERIFIED,
        "output_scope": "dbf_and_preview",
        # DBF layout is generated locally; acceptance by the official insurance portal is not verified.
        "official_format_verified": False,
        "summary": {
            "total_insured_employees": total_insured,
            "total_days_worked": total_days,
            "total_daily_wage": canonical_money(total_daily_wage),
            "total_monthly_wage": canonical_money(total_monthly_wage),
            "total_monthly_benefits": canonical_money(total_monthly_benefits),
            "total_insured_wage": canonical_money(total_insured_wage),
            "total_employee_share_7pct": canonical_money(total_emp_share),
            "total_employer_share_20pct": canonical_money(total_empr_20pct),
            "total_unemployment_3pct": canonical_money(total_unemp_3pct),
            "total_employer_share_23pct": canonical_money(total_empr_share),
            "total_insurance_payable": canonical_money(total_emp_share + total_empr_share),
        },
        "dskkar00": dskkar00_content,
        "dskwor00": dskwor00_content,
        "rows": ui_rows,
    }
    return run, kar_record, wor_records, payload


def export_insurance_disk(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
) -> dict[str, Any]:
    """Generates Tamin Ejtemaei (SSO) insurance list preview and text representations."""
    _run, _kar, _wor, payload = _prepare_insurance_disk_payload(db, company, user, run_id)
    return payload


def export_insurance_disk_zip(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
) -> tuple[str, bytes]:
    """Generates downloadable ZIP containing official DSKKAR00.DBF and DSKWOR00.DBF."""
    run, kar_record, wor_records, _payload = _prepare_insurance_disk_payload(db, company, user, run_id)
    zip_bytes = build_tamin_dbf_zip(kar_record, wor_records)
    filename = f"TAMIN_DBF_{run.year}_{run.month:02d}.zip"
    return filename, zip_bytes


def _prepare_tax_disk_payload(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
) -> tuple[PayrollRun, str, str, str, dict[str, Any]]:
    require_payroll_access(db, company, user)
    run = get_entity(db, PayrollRun, company, run_id)

    stmt = (
        select(PayrollSlip, Employee, EmployeeContract)
        .join(Employee, PayrollSlip.employee_id == Employee.id)
        .outerjoin(EmployeeContract, PayrollSlip.contract_id == EmployeeContract.id)
        .where(PayrollSlip.company_id == company, PayrollSlip.payroll_run_id == run_id)
        .order_by(Employee.employee_code.asc())
    )
    rows = db.execute(stmt).all()

    tax_lines = []
    wp_lines = []
    ui_rows = []
    total_tax = Decimal(0)
    total_gross = Decimal(0)
    total_continuous = Decimal(0)
    total_non_continuous = Decimal(0)
    total_insurance_exempt = Decimal(0)
    total_taxable = Decimal(0)

    for idx, (slip, emp, con) in enumerate(rows, start=1):
        gross = d(slip.gross_pay)
        overtime_pay = d(slip.overtime_pay)
        bonus_amount = d(slip.bonus_amount)
        non_continuous = overtime_pay + bonus_amount
        continuous = max(Decimal(0), gross - non_continuous)
        emp_ins = d(slip.employee_insurance)
        ins_2_7 = (
            round_irr(emp_ins * Decimal("2") / Decimal("7"))
            if (con is None or con.is_taxable)
            else Decimal(0)
        )
        taxable = d(slip.taxable_earnings)
        tax = d(slip.payroll_tax)

        total_gross += gross
        total_continuous += continuous
        total_non_continuous += non_continuous
        total_insurance_exempt += ins_2_7
        total_taxable += taxable
        total_tax += tax

        nat_id = (emp.national_id or "").strip()
        require(
            bool(nat_id) and set(nat_id) != {"0"},
            "payroll_employee_identity_missing",
            f"کد ملی واقعی کارمند {emp.employee_code} برای خروجی مالیات ثبت نشده است.",
            409,
        )
        fname = emp.first_name or ""
        lname = emp.last_name or ""
        contract_type = con.contract_type if con else "full_time"

        exemption_code = "0"
        if emp.is_veteran_or_child:
            exemption_code = "56"
        elif emp.is_science_park_staff:
            exemption_code = "91"
        elif emp.has_disability_charge:
            exemption_code = "25"
        elif emp.is_underdeveloped_region:
            exemption_code = "92"

        tax_line = (
            f"{idx},{nat_id},{fname} {lname},{contract_type},{slip.work_days},"
            f"{canonical_money(continuous)},{canonical_money(non_continuous)},"
            f"{canonical_money(ins_2_7)},{slip.gross_pay},{slip.base_pay},"
            f"{slip.taxable_earnings},{slip.payroll_tax},{exemption_code}"
        )
        tax_lines.append(tax_line)

        # Standardized WP (salary.tax.gov.ir) pipe-delimited record
        wp_lines.append(
            "|".join(
                [
                    str(idx),
                    nat_id,
                    fname,
                    lname,
                    contract_type,
                    str(int(d(slip.work_days))),
                    canonical_money(continuous),
                    canonical_money(non_continuous),
                    canonical_money(ins_2_7),
                    exemption_code,
                    slip.taxable_earnings,
                    slip.payroll_tax,
                ]
            )
        )

        ui_rows.append(
            {
                "row_number": idx,
                "employee_code": emp.employee_code,
                "employee_name": f"{fname} {lname}".strip(),
                "national_id": nat_id,
                "contract_type": contract_type,
                "work_days": slip.work_days,
                "continuous_earnings": canonical_money(continuous),
                "non_continuous_earnings": canonical_money(non_continuous),
                "insurance_2_7_exempt": canonical_money(ins_2_7),
                "gross_pay": slip.gross_pay,
                "taxable_earnings": slip.taxable_earnings,
                "payroll_tax": slip.payroll_tax,
            }
        )

    wk_content = (
        f"YEAR|MONTH|EMPLOYEES|CONTINUOUS_SUM|NON_CONTINUOUS_SUM|INS_EXEMPT_SUM|GROSS_SUM|TAXABLE_SUM|TAX_SUM\n"
        f"{run.year}|{run.month:02d}|{len(rows)}|{canonical_money(total_continuous)}|"
        f"{canonical_money(total_non_continuous)}|{canonical_money(total_insurance_exempt)}|"
        f"{canonical_money(total_gross)}|{canonical_money(total_taxable)}|{canonical_money(total_tax)}"
    )
    wp_content = (
        "ROW|NATIONAL_ID|FIRST_NAME|LAST_NAME|CONTRACT_TYPE|WORK_DAYS|CONTINUOUS|NON_CONTINUOUS|INS_2_7_EXEMPT|EXEMPTION_CODE|TAXABLE|TAX\n"
        + "\n".join(wp_lines)
    )
    tax_file_content = (
        "ROW,NATIONAL_ID,FULL_NAME,CONTRACT_TYPE,WORK_DAYS,CONTINUOUS_PAY,NON_CONTINUOUS_PAY,INS_2_7_EXEMPT,GROSS_PAY,BASE_PAY,TAXABLE_PAY,PAYROLL_TAX,EXEMPTION_CODE\n"
        + "\n".join(tax_lines)
    )

    rate_status = run.rate_status or "unverified_period_rates"
    rate_table_year = (
        run.rate_snapshot.get("jalali_year") if isinstance(run.rate_snapshot, dict) else run.year
    )
    payload = {
        "run_id": run.id,
        "title": run.title,
        "year": run.year,
        "month": run.month,
        "rate_table_year": rate_table_year,
        "rate_status": rate_status,
        "calculation_disclaimer": RATE_DISCLAIMER_UNVERIFIED
        if rate_status == "unverified_period_rates"
        else RATE_DISCLAIMER_VERIFIED,
        "output_scope": "wk_wp_and_csv",
        "official_format_verified": False,
        "summary": {
            "total_employees": len(rows),
            "total_continuous_earnings": canonical_money(total_continuous),
            "total_non_continuous_earnings": canonical_money(total_non_continuous),
            "total_insurance_2_7_exempt": canonical_money(total_insurance_exempt),
            "total_gross_pay": canonical_money(total_gross),
            "total_taxable_earnings": canonical_money(total_taxable),
            "total_payroll_tax": canonical_money(total_tax),
        },
        "wk_file": wk_content,
        "wp_file": wp_content,
        "tax_file": tax_file_content,
        "rows": ui_rows,
    }
    return run, wk_content, wp_content, tax_file_content, payload


def export_tax_disk(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
) -> dict[str, Any]:
    """Generates standardized Payroll Tax List (WK/WP + CSV)."""
    _run, _wk, _wp, _csv, payload = _prepare_tax_disk_payload(db, company, user, run_id)
    return payload


def export_tax_disk_zip(
    db: Session,
    company: str,
    user: m.User,
    run_id: str,
) -> tuple[str, bytes]:
    """Generates downloadable ZIP containing WK.TXT, WP.TXT, and TAX_PAYROLL.CSV."""
    run, wk_content, wp_content, tax_file_content, _payload = _prepare_tax_disk_payload(
        db, company, user, run_id
    )
    zip_bytes = build_tax_zip(wk_content, wp_content, tax_file_content)
    filename = f"TAX_PAYROLL_{run.year}_{run.month:02d}.zip"
    return filename, zip_bytes


def reverse_calculate_payroll(
    db: Session,
    company: str,
    user: m.User,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Reverse-calculates salary items from a target net or gross pay amount."""
    require_payroll_access(db, company, user)

    target_amount = d(data.get("target_amount"))
    require(target_amount > Decimal(0), "invalid_target_amount", "مبلغ هدف باید بزرگ‌تر از صفر باشد.")

    custom_rates = None
    period = None
    if data.get("period_id"):
        period = get_entity(db, m.Period, company, str(data["period_id"]))
        custom_rates = period.payroll_rates

    if data.get("year") is not None:
        year = int(data["year"])
    elif period is not None and period.start_date is not None:
        year = jdatetime.date.fromgregorian(date=period.start_date).year
    else:
        year = jdatetime.date.today().year
    month = int(data.get("month") or 1)
    days_in_month = int(data.get("days_in_month") or _month_days(year, month))

    emp_dict: dict[str, Any] = {}
    if data.get("employee_id"):
        emp = get_entity(db, Employee, company, str(data["employee_id"]))
        emp_dict = serialize_employee(emp)

    for key in (
        "marital_status",
        "children_count",
        "is_veteran_or_child",
        "is_foreign_national",
        "is_science_park_staff",
        "has_disability_charge",
        "is_underdeveloped_region",
        "is_retired",
    ):
        if data.get(key) is not None:
            emp_dict[key] = data[key]

    contract_overrides = {
        k: data[k]
        for k in (
            "contract_type",
            "is_insured",
            "is_taxable",
            "housing_allowance",
            "grocery_allowance",
            "marital_allowance",
            "child_allowance",
            "tenure_allowance",
        )
        if data.get(k) is not None
    }

    timesheet = {
        "work_days": data["work_days"] if data.get("work_days") is not None else days_in_month,
        "overtime_hours": data.get("overtime_hours", "0"),
        "bonus_amount": data.get("bonus_amount", "0"),
        "advance_payment": data.get("advance_payment", "0"),
        "loan_installment": data.get("loan_installment", "0"),
        "other_deductions": data.get("other_deductions", "0"),
    }

    target_date = period.end if period is not None else jdatetime.date(year, month, 1).togregorian()
    rate_set = select_rate_set_for_date(db, company, target_date, jalali_year=year)

    return calculate_reverse_payroll(
        target_amount=target_amount,
        target_mode=str(data.get("target_mode") or "net"),
        decomposition_mode=str(data.get("decomposition_mode") or "custom_allowances"),
        employee=emp_dict,
        contract_overrides=contract_overrides,
        timesheet=timesheet,
        days_in_month=days_in_month,
        year=year,
        custom_rates=custom_rates,
        rate_set=rate_set_to_snapshot(rate_set) if rate_set else None,
    )
