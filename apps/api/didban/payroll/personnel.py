"""Employment history and daily attendance for confidential payroll."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import required_text
from didban.ledger.journal_references import branch_visible, require_branch
from didban.persistence.journal_models import Journal
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import FiscalMonth
from didban.persistence.payroll_models import EmploymentAgreement, PayrollAttendance, PayrollSlip
from didban.trade.orders import lock_current_membership

WageBasis = Literal["monthly", "daily", "hourly", "piecework"]
RIAL_PATTERN: Final = r"^[0-9]{1,24}$"
_RIAL = re.compile(RIAL_PATTERN)
DAY_MINUTES: Final = 24 * 60


@dataclass(frozen=True)
class AgreementInput:
    version: int
    reference: str
    signed_on: date
    effective_from: date
    effective_through: date | None
    job_title: str
    workplace: str
    wage_basis: WageBasis
    base_wage_irr: str
    working_terms: str
    additional_terms: str | None
    evidence: str
    fixed_benefits_irr: str | None = None
    wage_day_minutes: int | None = None


@dataclass(frozen=True)
class AttendanceInput:
    version: int
    regular_minutes: int
    overtime_minutes: int
    paid_leave_minutes: int
    unpaid_leave_minutes: int
    evidence: str


def rial(raw: str, field: str, *, positive: bool = False) -> int:
    if not _RIAL.fullmatch(raw) or (positive and int(raw) == 0):
        raise InvalidInputError("provide a supported whole rial amount", field_name=field)
    return int(raw)


def lock_employee(session: Session, access: CompanyAccess, employee_id: uuid.UUID) -> None:
    key = f"didban.payroll.employee:{access.company_id}:{employee_id}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def employee(
    session: Session, access: CompanyAccess, employee_id: uuid.UUID, *, write: bool = False
) -> MasterDataRecord:
    access.require("payroll", "view")
    query = select(MasterDataRecord).where(
        MasterDataRecord.company_id == access.company_id,
        MasterDataRecord.id == employee_id,
        MasterDataRecord.kind == "employee",
    )
    if write:
        query = query.with_for_update(read=True).execution_options(populate_existing=True)
    row = session.scalar(query)
    if row is None or not branch_visible(access, row.branch_id):
        raise NotFoundError("employee not found")
    if write:
        if not row.is_active:
            raise InvalidInputError("select an active employee", field_name="employee_id")
        require_branch(session, access, row.branch_id, lock=True)
    return row


def _agreements(access: CompanyAccess, employee_id: uuid.UUID) -> Select:
    return (
        select(EmploymentAgreement)
        .where(
            EmploymentAgreement.company_id == access.company_id,
            EmploymentAgreement.employee_id == employee_id,
        )
        .order_by(EmploymentAgreement.version.desc())
    )


def agreements(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    *,
    offset: int = 0,
    limit: int | None = 100,
) -> list[EmploymentAgreement]:
    employee(session, access, employee_id)
    query = _agreements(access, employee_id)
    if access.branch_scope != "all":
        query = query.where(EmploymentAgreement.branch_id.in_(access.branch_ids))
    return list(session.scalars(query.offset(offset).limit(limit)))


def _agreement_on(
    session: Session, access: CompanyAccess, employee_id: uuid.UUID, work_date: date
) -> EmploymentAgreement:
    # Select the recorded amendment first, so an expired amendment cannot revive older terms.
    agreement = session.scalar(
        _agreements(access, employee_id)
        .where(EmploymentAgreement.effective_from <= work_date)
        .limit(1)
    )
    if (
        agreement is None
        or not branch_visible(access, agreement.branch_id)
        or (agreement.effective_through is not None and agreement.effective_through < work_date)
    ):
        raise InvalidInputError("no employment agreement covers the date", field_name="work_date")
    return agreement


def _require_unaccrued(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    day: date,
    *,
    subsequent: bool = False,
) -> None:
    slip, month = PayrollSlip, FiscalMonth
    claimed = (
        select(1)
        .select_from(slip)
        .join(
            month,
            and_(
                month.company_id == slip.company_id,
                month.fiscal_year == slip.fiscal_year,
                month.month == slip.fiscal_month,
            ),
        )
        .join(
            Journal, and_(Journal.company_id == slip.company_id, Journal.payroll_slip_id == slip.id)
        )
        .where(
            slip.company_id == access.company_id,
            slip.employee_id == employee_id,
            month.end_date >= day,
            Journal.posted_at.is_not(None),
        )
    )
    if not subsequent:
        claimed = claimed.where(month.start_date <= day)
    if session.scalar(select(claimed.exists())):
        raise ConflictError("the effective date is included in an accrued payroll period")


def save_agreement(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    values: AgreementInput,
) -> EmploymentAgreement:
    access = lock_current_membership(session, access)
    access.require("employment_agreements", _write_action(values.version))
    lock_employee(session, access, employee_id)
    worker = employee(session, access, employee_id, write=True)
    latest = session.scalar(_agreements(access, employee_id).limit(1))
    version = latest.version if latest is not None else 0
    if values.version != version:
        raise ConflictError("employment agreement changed", field_name="version")
    if latest is not None and values.effective_from < latest.effective_from:
        raise InvalidInputError(
            "select a date on or after the most recent agreement", field_name="effective_from"
        )
    if values.effective_through is not None and values.effective_through < values.effective_from:
        raise InvalidInputError(
            "the end date precedes the effective date", field_name="effective_through"
        )
    _require_unaccrued(session, access, employee_id, values.effective_from, subsequent=True)
    row = EmploymentAgreement(
        company_id=access.company_id,
        employee_id=worker.id,
        branch_id=worker.branch_id,
        version=version + 1,
        signed_on=values.signed_on,
        effective_from=values.effective_from,
        effective_through=values.effective_through,
        reference=required_text(values.reference, "reference", maximum=120),
        job_title=required_text(values.job_title, "job_title", maximum=200),
        workplace=required_text(values.workplace, "workplace", maximum=200),
        wage_basis=values.wage_basis,
        base_wage_irr=Decimal(rial(values.base_wage_irr, "base_wage_irr", positive=True)),
        fixed_benefits_irr=(
            Decimal(rial(values.fixed_benefits_irr, "fixed_benefits_irr"))
            if values.fixed_benefits_irr is not None else None
        ),
        wage_day_minutes=values.wage_day_minutes,
        working_terms=required_text(values.working_terms, "working_terms", maximum=1000),
        additional_terms=(
            required_text(values.additional_terms, "additional_terms", maximum=1000)
            if values.additional_terms is not None
            else None
        ),
        evidence=required_text(values.evidence, "evidence", maximum=240),
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    record_audit(
        session,
        access,
        event="payroll.employment_version_recorded",
        detail={"employee_id": str(employee_id), "version": row.version},
    )
    return row


def attendance_query(
    access: CompanyAccess, employee_id: uuid.UUID, start: date, end: date
) -> Select:
    row, agreement = PayrollAttendance, EmploymentAgreement
    query = (
        select(row)
        .join(
            agreement,
            and_(
                agreement.company_id == row.company_id,
                agreement.employee_id == row.employee_id,
                agreement.version == row.agreement_version,
            ),
        )
        .where(
            row.company_id == access.company_id,
            row.employee_id == employee_id,
            row.work_date.between(start, end),
        )
    )
    if access.branch_scope != "all":
        query = query.where(agreement.branch_id.in_(access.branch_ids))
    return query


def attendance(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    start: date,
    end: date,
    *,
    offset: int = 0,
    limit: int | None = 100,
) -> list[PayrollAttendance]:
    employee(session, access, employee_id)
    if end < start:
        raise InvalidInputError("select an inclusive date range", field_name="start_date")
    query = attendance_query(access, employee_id, start, end).order_by(
        PayrollAttendance.work_date, PayrollAttendance.version.desc()
    )
    return list(session.scalars(query.offset(offset).limit(limit)))


def save_attendance(
    session: Session,
    access: CompanyAccess,
    employee_id: uuid.UUID,
    work_date: date,
    values: AttendanceInput,
) -> PayrollAttendance:
    access = lock_current_membership(session, access)
    access.require("attendance", _write_action(values.version))
    lock_employee(session, access, employee_id)
    worker = employee(session, access, employee_id, write=True)
    _require_unaccrued(session, access, employee_id, work_date)
    agreement = _agreement_on(session, access, employee_id, work_date)
    if agreement.branch_id != worker.branch_id:
        raise InvalidInputError(
            "the agreement belongs to a different branch", field_name="work_date"
        )
    latest = (
        session.scalar(
            select(func.max(PayrollAttendance.version)).where(
                PayrollAttendance.company_id == access.company_id,
                PayrollAttendance.employee_id == employee_id,
                PayrollAttendance.work_date == work_date,
            )
        )
        or 0
    )
    if values.version != latest:
        raise ConflictError("attendance changed", field_name="version")
    minutes = (
        values.regular_minutes,
        values.overtime_minutes,
        values.paid_leave_minutes,
        values.unpaid_leave_minutes,
    )
    if min(minutes) < 0 or sum(minutes) > DAY_MINUTES:
        raise InvalidInputError(
            "total attendance must fit within one day", field_name="regular_minutes"
        )
    row = PayrollAttendance(
        company_id=access.company_id,
        employee_id=employee_id,
        work_date=work_date,
        version=latest + 1,
        agreement_version=agreement.version,
        regular_minutes=values.regular_minutes,
        overtime_minutes=values.overtime_minutes,
        paid_leave_minutes=values.paid_leave_minutes,
        unpaid_leave_minutes=values.unpaid_leave_minutes,
        evidence=required_text(values.evidence, "evidence", maximum=240),
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    record_audit(
        session,
        access,
        event="payroll.attendance_version_recorded",
        detail={
            "employee_id": str(employee_id),
            "work_date": work_date.isoformat(),
            "version": row.version,
        },
    )
    return row


def _write_action(version: int) -> str:
    return "create" if version == 0 else "edit"
