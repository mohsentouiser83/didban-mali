"""Append-only employment, attendance, and payroll accrual identities."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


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
