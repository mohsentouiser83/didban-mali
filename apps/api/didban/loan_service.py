"""Employee loans and salary advances recovered through payroll.

Installments are *reserved* by a payroll slip while its run is editable and are
only marked *deducted* when the run's payroll journal is posted. The slip fields
``loan_installment`` and ``advance_payment`` are managed from reservations and
cannot be overridden manually while a reservation exists.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_service import capabilities
from .errors import DomainError, require
from .loan_ledger import (
    LOAN_KINDS,
    _d,
    _installments,
    _locked_loan,
    from_month_index,
    month_index,
)
from .money_type import canonical_money
from .numbering_service import allocate_number
from .payroll_models import (
    Employee,
    EmployeeLoan,
    EmployeeLoanInstallment,
    PayrollRun,
    PayrollSlip,
)
from .payroll_service import _require_editable_run, resync_slip_loan_fields
from .security import require_payroll_access
from .services import check_version, get_entity
from .workflow import audit

MAX_INSTALLMENTS = 120


# --- helpers -----------------------------------------------------------------


def split_schedule(principal: Decimal, count: int) -> list[Decimal]:
    """Equal whole-unit installments; the last absorbs the remainder."""
    require(count >= 1, "invalid_installment_count", "تعداد اقساط باید حداقل یک باشد.")
    per = (principal / count).quantize(Decimal("1"), rounding=ROUND_DOWN)
    require(per > 0, "installment_too_small", "مبلغ هر قسط باید بیشتر از صفر باشد.")
    amounts = [per] * count
    amounts[-1] = principal - per * (count - 1)
    return amounts


def _require_prepare(db: Session, company: str, user: m.User) -> None:
    require_payroll_access(db, company, user, write=True)
    require(
        capabilities(db, company, user)["can_prepare"],
        "permission_denied",
        "اجازه مدیریت وام و مساعده کارکنان ندارید.",
        403,
    )


# --- serializers -------------------------------------------------------------


def serialize_installment(item: EmployeeLoanInstallment) -> dict[str, Any]:
    return {
        "id": item.id,
        "loan_id": item.loan_id,
        "sequence": item.sequence,
        "due_year": item.due_year,
        "due_month": item.due_month,
        "amount": item.amount,
        "status": item.status,
        "payroll_run_id": item.payroll_run_id,
        "payroll_slip_id": item.payroll_slip_id,
        "journal_id": item.journal_id,
        "deducted_at": item.deducted_at.isoformat() if item.deducted_at else None,
        "version": item.version,
    }


def serialize_loan(
    loan: EmployeeLoan,
    installments: list[EmployeeLoanInstallment] | None = None,
    employee: Employee | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": loan.id,
        "employee_id": loan.employee_id,
        "loan_number": loan.loan_number,
        "kind": loan.kind,
        "principal": loan.principal,
        "installment_count": loan.installment_count,
        "first_year": loan.first_year,
        "first_month": loan.first_month,
        "grant_date": loan.grant_date.isoformat() if loan.grant_date else None,
        "status": loan.status,
        "description": loan.description,
        "cancel_reason": loan.cancel_reason,
        "cancelled_at": loan.cancelled_at.isoformat() if loan.cancelled_at else None,
        "version": loan.version,
    }
    if employee is not None:
        data["employee_code"] = employee.employee_code
        data["employee_name"] = f"{employee.first_name} {employee.last_name}".strip()
    if installments is not None:
        deducted = sum((_d(i.amount) for i in installments if i.status == "deducted"), Decimal("0"))
        cancelled = sum((_d(i.amount) for i in installments if i.status == "cancelled"), Decimal("0"))
        outstanding = sum(
            (_d(i.amount) for i in installments if i.status in ("pending", "reserved")), Decimal("0")
        )
        data["installments"] = [serialize_installment(i) for i in installments]
        data["deducted_total"] = canonical_money(deducted)
        data["outstanding_total"] = canonical_money(outstanding)
        data["cancelled_total"] = canonical_money(cancelled)
    return data


def _resync_affected_slips(
    db: Session, company: str, slip_refs: set[tuple[str, str]], kinds: set[str]
) -> None:
    for run_id, slip_id in sorted(slip_refs):
        run = get_entity(db, PayrollRun, company, run_id)
        slip = get_entity(db, PayrollSlip, company, slip_id)
        resync_slip_loan_fields(db, company, run, slip, kinds)


def _require_runs_editable(db: Session, company: str, run_ids: set[str]) -> None:
    for run_id in sorted(run_ids):
        run = get_entity(db, PayrollRun, company, run_id)
        _require_editable_run(db, company, run)
        require(
            run.status == "calculated",
            "payroll_run_not_editable",
            "قسط در لیست حقوقی رزرو شده که دیگر قابل ویرایش نیست.",
            409,
        )


# --- public operations ---------------------------------------------------------


def _auto_attach(db: Session, company: str, loan: EmployeeLoan) -> None:
    """Reserve due installments into the earliest editable calculated run of this employee."""
    first = month_index(loan.first_year, loan.first_month)
    rows = db.execute(
        select(PayrollRun, PayrollSlip)
        .join(
            PayrollSlip,
            (PayrollSlip.company_id == PayrollRun.company_id) & (PayrollSlip.payroll_run_id == PayrollRun.id),
        )
        .where(
            PayrollRun.company_id == company,
            PayrollRun.status == "calculated",
            PayrollSlip.employee_id == loan.employee_id,
            PayrollRun.year * 12 + PayrollRun.month - 1 >= first,
        )
        .order_by(PayrollRun.year, PayrollRun.month)
    ).all()
    for run, slip in rows:
        try:
            _require_editable_run(db, company, run)
        except DomainError:
            continue
        resync_slip_loan_fields(db, company, run, slip, {loan.kind})
        return


def create_loan(db: Session, company: str, user: m.User, data: dict[str, Any]) -> dict[str, Any]:
    _require_prepare(db, company, user)
    employee = get_entity(db, Employee, company, data["employee_id"])
    require(employee.active, "employee_inactive", "کارمند غیرفعال است.", 409)
    kind = data.get("kind", "loan")
    require(kind in LOAN_KINDS, "invalid_loan_kind", "نوع وام نامعتبر است.")
    principal = _d(data.get("principal"))
    require(principal > 0, "invalid_principal", "مبلغ وام باید بیشتر از صفر باشد.")
    require(principal == principal.to_integral_value(), "invalid_principal", "مبلغ وام باید عدد صحیح باشد.")
    count = int(data.get("installment_count") or 1)
    require(
        1 <= count <= MAX_INSTALLMENTS,
        "invalid_installment_count",
        f"تعداد اقساط باید بین ۱ و {MAX_INSTALLMENTS} باشد.",
    )
    first_year, first_month = int(data["first_year"]), int(data["first_month"])
    require(1 <= first_month <= 12, "invalid_month", "ماه شروع اقساط نامعتبر است.")
    amounts = split_schedule(principal, count)

    loan = EmployeeLoan(
        company_id=company,
        employee_id=employee.id,
        loan_number=allocate_number(db, company, "employee_loan", EmployeeLoan, "loan_number"),
        kind=kind,
        principal=canonical_money(principal),
        installment_count=count,
        first_year=first_year,
        first_month=first_month,
        grant_date=data["grant_date"],
        status="active",
        description=(data.get("description") or "").strip() or None,
        created_by=user.id,
    )
    db.add(loan)
    db.flush()
    start = month_index(first_year, first_month)
    for seq, amount in enumerate(amounts, start=1):
        year, month = from_month_index(start + seq - 1)
        db.add(
            EmployeeLoanInstallment(
                company_id=company,
                loan_id=loan.id,
                employee_id=employee.id,
                sequence=seq,
                due_year=year,
                due_month=month,
                amount=canonical_money(amount),
                status="pending",
            )
        )
    db.flush()
    _auto_attach(db, company, loan)
    audit(
        db,
        company,
        user.id,
        "employee_loan.created",
        loan.id,
        {"loan_number": loan.loan_number, "kind": kind, "principal": loan.principal, "count": count},
    )
    return serialize_loan(loan, _installments(db, company, loan.id), employee)


def list_loans(
    db: Session,
    company: str,
    user: m.User,
    employee_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    stmt = select(EmployeeLoan).where(EmployeeLoan.company_id == company)
    if employee_id:
        stmt = stmt.where(EmployeeLoan.employee_id == employee_id)
    if status:
        stmt = stmt.where(EmployeeLoan.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    loans = db.scalars(
        stmt.order_by(EmployeeLoan.grant_date.desc(), EmployeeLoan.loan_number.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    employees = {
        e.id: e
        for e in db.scalars(
            select(Employee).where(
                Employee.company_id == company, Employee.id.in_({loan.employee_id for loan in loans} or {""})
            )
        ).all()
    }
    items = [
        serialize_loan(loan, _installments(db, company, loan.id), employees.get(loan.employee_id))
        for loan in loans
    ]
    for item in items:
        item.pop("installments", None)
    return {"items": items, "total": total}


def get_loan(db: Session, company: str, user: m.User, loan_id: str) -> dict[str, Any]:
    require_payroll_access(db, company, user)
    loan = get_entity(db, EmployeeLoan, company, loan_id)
    employee = db.get(Employee, loan.employee_id)
    return serialize_loan(loan, _installments(db, company, loan.id), employee)


def cancel_loan(
    db: Session, company: str, user: m.User, loan_id: str, expected_version: int, reason: str
) -> dict[str, Any]:
    _require_prepare(db, company, user)
    loan = _locked_loan(db, company, loan_id)
    check_version(loan, expected_version)
    require(loan.status == "active", "loan_not_active", "فقط وام فعال قابل لغو است.", 409)
    reason = (reason or "").strip()
    require(bool(reason), "cancel_reason_required", "دلیل لغو را وارد کنید.")
    items = _installments(db, company, loan.id)
    open_items = [i for i in items if i.status in ("pending", "reserved")]
    require(bool(open_items), "loan_fully_deducted", "همهٔ اقساط این وام کسر شده است.", 409)
    reserved = [i for i in open_items if i.status == "reserved"]
    _require_runs_editable(db, company, {i.payroll_run_id for i in reserved if i.payroll_run_id})

    slip_refs = {
        (i.payroll_run_id, i.payroll_slip_id) for i in reserved if i.payroll_run_id and i.payroll_slip_id
    }
    for item in open_items:
        item.status = "cancelled"
        item.payroll_run_id = None
        item.payroll_slip_id = None
        item.version += 1
    has_deducted = any(i.status == "deducted" for i in items)
    loan.status = "cancelled"
    loan.cancel_reason = reason
    loan.cancelled_by = user.id
    loan.cancelled_at = datetime.now(timezone.utc)
    loan.version += 1
    db.flush()
    _resync_affected_slips(db, company, slip_refs, {loan.kind})
    audit(
        db,
        company,
        user.id,
        "employee_loan.cancelled",
        loan.id,
        {"reason": reason, "cancelled_installments": len(open_items), "had_deductions": has_deducted},
    )
    return serialize_loan(loan, _installments(db, company, loan.id))


def defer_installment(
    db: Session,
    company: str,
    user: m.User,
    loan_id: str,
    installment_id: str,
    expected_version: int,
) -> dict[str, Any]:
    """Move an open installment to the month after the loan's last scheduled installment."""
    _require_prepare(db, company, user)
    loan = _locked_loan(db, company, loan_id)
    check_version(loan, expected_version)
    require(loan.status == "active", "loan_not_active", "فقط اقساط وام فعال قابل تعویق است.", 409)
    items = _installments(db, company, loan.id)
    item = next((i for i in items if i.id == installment_id), None)
    require(item is not None, "not_found", "قسط پیدا نشد.", 404)
    require(
        item.status in ("pending", "reserved"),
        "installment_not_deferrable",
        "فقط قسط کسرنشده قابل تعویق است.",
        409,
    )
    slip_ref = None
    new_index = max(month_index(i.due_year, i.due_month) for i in items if i.status != "cancelled") + 1
    if item.status == "reserved":
        _require_runs_editable(db, company, {item.payroll_run_id})
        run = get_entity(db, PayrollRun, company, item.payroll_run_id)
        new_index = max(new_index, month_index(run.year, run.month) + 1)
        slip_ref = (item.payroll_run_id, item.payroll_slip_id)
    old = (item.due_year, item.due_month)
    item.due_year, item.due_month = from_month_index(new_index)
    item.sequence = max(i.sequence for i in items) + 1
    item.status = "pending"
    item.payroll_run_id = None
    item.payroll_slip_id = None
    item.version += 1
    loan.version += 1
    db.flush()
    if slip_ref:
        _resync_affected_slips(db, company, {slip_ref}, {loan.kind})
    audit(
        db,
        company,
        user.id,
        "employee_loan.installment_deferred",
        loan.id,
        {"installment_id": item.id, "from": list(old), "to": [item.due_year, item.due_month]},
    )
    return serialize_loan(loan, _installments(db, company, loan.id))
