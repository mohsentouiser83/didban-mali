"""Append-only employment, attendance, and payroll accrual identities."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class EmployeeLoan(Base):
    __tablename__ = "employee_loans"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    employee_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    kind: Mapped[str] = mapped_column(String(10))
    agreed_on: Mapped[date] = mapped_column(Date)
    principal_irr: Mapped[Decimal] = mapped_column(Numeric)
    reference: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[str] = mapped_column(String(240))
    schedule: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    request_key: Mapped[str] = mapped_column(String(160))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class EmployeeLoanEvent(Base):
    __tablename__ = "employee_loan_events"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_version: Mapped[int] = mapped_column(Integer)
    loan_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(20))
    document_date: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    installment_position: Mapped[int | None] = mapped_column(Integer)
    payroll_slip_id: Mapped[uuid.UUID | None] = _uuid()
    principal_account_id: Mapped[uuid.UUID] = _uuid()


class EmploymentAgreement(Base):
    __tablename__ = "employment_agreement_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    employee_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    reference: Mapped[str] = mapped_column(String(120))
    signed_on: Mapped[date] = mapped_column(Date)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_through: Mapped[date | None] = mapped_column(Date)
    job_title: Mapped[str] = mapped_column(String(200))
    workplace: Mapped[str] = mapped_column(String(200))
    wage_basis: Mapped[str] = mapped_column(String(10))
    base_wage_irr: Mapped[Decimal] = mapped_column(Numeric)
    fixed_benefits_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    wage_day_minutes: Mapped[int | None] = mapped_column(Integer)
    working_terms: Mapped[str] = mapped_column(String(1000))
    additional_terms: Mapped[str | None] = mapped_column(String(1000))
    evidence: Mapped[str] = mapped_column(String(240))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PayrollAttendance(Base):
    __tablename__ = "payroll_attendance_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    employee_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    work_date: Mapped[date] = mapped_column(Date, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    agreement_version: Mapped[int] = mapped_column(Integer)
    regular_minutes: Mapped[int] = mapped_column(Integer)
    overtime_minutes: Mapped[int] = mapped_column(Integer)
    paid_leave_minutes: Mapped[int] = mapped_column(Integer)
    unpaid_leave_minutes: Mapped[int] = mapped_column(Integer)
    evidence: Mapped[str] = mapped_column(String(240))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class MonthlyWork(Base):
    __tablename__ = "payroll_monthly_work_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    employee_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    fiscal_month: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    method: Mapped[str] = mapped_column(String(10))
    snapshot: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PayrollAnnualRules(Base):
    __tablename__ = "payroll_annual_rules"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    rules: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PayrollBenefitApproval(Base):
    __tablename__ = "payroll_benefit_approvals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    employee_id: Mapped[uuid.UUID] = _uuid()
    fiscal_year: Mapped[int] = mapped_column(SmallInteger)
    kind: Mapped[str] = mapped_column(String(12))
    fiscal_month: Mapped[int | None] = mapped_column(SmallInteger)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    rules_version: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSONB)
    approved_by: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()


class PayrollSlip(Base):
    __tablename__ = "payroll_slips"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    employee_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    fiscal_year: Mapped[int] = mapped_column(Integer)
    fiscal_month: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PayrollPayment(Base):
    __tablename__ = "payroll_payments"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    slip_id: Mapped[uuid.UUID] = _uuid()
    instrument_id: Mapped[uuid.UUID] = _uuid()
    instrument_kind: Mapped[str] = mapped_column(String(20))
    payment_date: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    reference: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[str] = mapped_column(String(240))
    request_key: Mapped[str] = mapped_column(String(160))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PayrollDeductionList(Base):
    __tablename__ = "payroll_deduction_lists"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(Integer)
    fiscal_month: Mapped[int] = mapped_column(Integer)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    kind: Mapped[str] = mapped_column(String(10))
    digest: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PayrollDeductionListApproval(Base):
    __tablename__ = "payroll_deduction_list_approvals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    list_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()
