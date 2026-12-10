"""Loan installment ledger used by payroll: reservation, slip sync and deduction on posting.

This is the low-level layer below both ``payroll_service`` and ``loan_service``; it must
not import either of them. User-facing loan operations live in ``loan_service``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .errors import DomainError, require
from .money_type import canonical_money
from .payroll_models import EmployeeLoan, EmployeeLoanInstallment, PayrollRun, PayrollSlip

LOAN_KINDS = ("loan", "advance")
KIND_FIELD = {"loan": "loan_installment", "advance": "advance_payment"}


def _d(value: Any) -> Decimal:
    try:
        return Decimal(str(value or "0"))
    except (InvalidOperation, ValueError) as err:
        raise DomainError("invalid_amount", "مبلغ نامعتبر است.") from err


def month_index(year: int, month: int) -> int:
    return int(year) * 12 + int(month) - 1


def from_month_index(index: int) -> tuple[int, int]:
    return index // 12, index % 12 + 1


def _installments(db: Session, company: str, loan_id: str) -> list[EmployeeLoanInstallment]:
    return list(
        db.scalars(
            select(EmployeeLoanInstallment)
            .where(
                EmployeeLoanInstallment.company_id == company,
                EmployeeLoanInstallment.loan_id == loan_id,
            )
            .order_by(
                EmployeeLoanInstallment.due_year,
                EmployeeLoanInstallment.due_month,
                EmployeeLoanInstallment.sequence,
            )
        ).all()
    )


def _locked_loan(db: Session, company: str, loan_id: str) -> EmployeeLoan:
    loan = db.scalar(
        select(EmployeeLoan)
        .where(EmployeeLoan.company_id == company, EmployeeLoan.id == loan_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    require(loan is not None, "not_found", "وام پیدا نشد.", 404)
    return loan


def reserve_for_slip(db: Session, company: str, run: PayrollRun, slip_id: str, employee_id: str) -> None:
    """Reserve pending installments of active loans due on or before the run month."""
    run_index = month_index(run.year, run.month)
    rows = db.scalars(
        select(EmployeeLoanInstallment)
        .join(
            EmployeeLoan,
            (EmployeeLoan.company_id == EmployeeLoanInstallment.company_id)
            & (EmployeeLoan.id == EmployeeLoanInstallment.loan_id),
        )
        .where(
            EmployeeLoanInstallment.company_id == company,
            EmployeeLoanInstallment.employee_id == employee_id,
            EmployeeLoanInstallment.status == "pending",
            EmployeeLoan.status == "active",
            EmployeeLoanInstallment.due_year * 12 + EmployeeLoanInstallment.due_month - 1 <= run_index,
        )
        .with_for_update()
    ).all()
    for item in rows:
        item.status = "reserved"
        item.payroll_run_id = run.id
        item.payroll_slip_id = slip_id
        item.version += 1
    if rows:
        db.flush()


def reserved_totals(db: Session, company: str, slip_id: str) -> dict[str, Decimal]:
    totals = {kind: Decimal("0") for kind in LOAN_KINDS}
    # Sum in Python: Money is stored as canonical text.
    items = db.execute(
        select(EmployeeLoan.kind, EmployeeLoanInstallment.amount)
        .join(
            EmployeeLoan,
            (EmployeeLoan.company_id == EmployeeLoanInstallment.company_id)
            & (EmployeeLoan.id == EmployeeLoanInstallment.loan_id),
        )
        .where(
            EmployeeLoanInstallment.company_id == company,
            EmployeeLoanInstallment.payroll_slip_id == slip_id,
            EmployeeLoanInstallment.status == "reserved",
        )
    ).all()
    for kind, amount in items:
        totals[kind] = totals.get(kind, Decimal("0")) + _d(amount)
    return totals


def managed_kinds(db: Session, company: str, slip_id: str) -> set[str]:
    totals = reserved_totals(db, company, slip_id)
    return {kind for kind, total in totals.items() if total > 0}


def sync_slip_loans(
    db: Session,
    company: str,
    run: PayrollRun,
    slip: PayrollSlip,
    submitted: dict[str, Any] | None = None,
) -> None:
    """Reserve due installments and set managed slip fields; reject conflicting overrides.

    Must run before recalculation, inside the caller's transaction.
    """
    reserve_for_slip(db, company, run, slip.id, slip.employee_id)
    totals = reserved_totals(db, company, slip.id)
    for kind, field in KIND_FIELD.items():
        total = totals.get(kind, Decimal("0"))
        if total <= 0:
            continue
        value = (submitted or {}).get(field)
        require(
            value is None or _d(value) == total,
            "loan_field_managed",
            "این مبلغ از اقساط وام/مساعده محاسبه می‌شود و قابل ویرایش دستی نیست. قسط را از صفحهٔ وام تعویق دهید.",
            409,
        )
        setattr(slip, field, canonical_money(total))


def verify_run_reservations(db: Session, company: str, run: PayrollRun) -> None:
    """Ensure each slip's managed fields equal its reserved installments before posting."""
    slips = db.scalars(
        select(PayrollSlip).where(PayrollSlip.company_id == company, PayrollSlip.payroll_run_id == run.id)
    ).all()
    for slip in slips:
        totals = reserved_totals(db, company, slip.id)
        for kind, field in KIND_FIELD.items():
            total = totals.get(kind, Decimal("0"))
            if total <= 0:
                continue
            require(
                _d(getattr(slip, field)) == total,
                "loan_reservation_mismatch",
                "مبلغ اقساط فیش با اقساط رزروشده منطبق نیست. لیست حقوق را دوباره محاسبه کنید.",
                409,
            )
            require(
                _d(slip.uncollected_deductions) <= 0,
                "loan_installment_uncollectible",
                "خالص پرداختی برای کسر کامل قسط کافی نیست. قسط را تعویق دهید.",
                409,
            )


def on_payroll_run_posted(db: Session, company: str, run: PayrollRun, journal_id: str) -> None:
    verify_run_reservations(db, company, run)
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(EmployeeLoanInstallment)
        .where(
            EmployeeLoanInstallment.company_id == company,
            EmployeeLoanInstallment.payroll_run_id == run.id,
            EmployeeLoanInstallment.status == "reserved",
        )
        .with_for_update()
    ).all()
    loan_ids = set()
    for item in rows:
        item.status = "deducted"
        item.journal_id = journal_id
        item.deducted_at = now
        item.version += 1
        loan_ids.add(item.loan_id)
    db.flush()
    for loan_id in sorted(loan_ids):
        loan = _locked_loan(db, company, loan_id)
        remaining = [i for i in _installments(db, company, loan_id) if i.status in ("pending", "reserved")]
        if loan.status == "active" and not remaining:
            loan.status = "settled"
            loan.version += 1
    db.flush()


def employee_has_loans(db: Session, company: str, employee_id: str) -> bool:
    return bool(
        db.scalar(
            select(EmployeeLoan.id)
            .where(EmployeeLoan.company_id == company, EmployeeLoan.employee_id == employee_id)
            .limit(1)
        )
    )
