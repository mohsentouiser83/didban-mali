"""Loan terms, installment schedules and guarantees held in treasury."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class TreasuryCommitment(Base):
    __tablename__ = "treasury_commitments"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(24))
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    bank_account_id: Mapped[uuid.UUID | None] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    loan_class: Mapped[str | None] = mapped_column(String(10))
    document_date: Mapped[date] = mapped_column(Date)
    maturity_date: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    reference: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[str] = mapped_column(String(240))
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class LoanInstallment(Base):
    __tablename__ = "treasury_loan_installments"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    commitment_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    due_date: Mapped[date] = mapped_column(Date)
    principal_irr: Mapped[Decimal] = mapped_column(Numeric)
    interest_irr: Mapped[Decimal] = mapped_column(Numeric)
    penalty_irr: Mapped[Decimal] = mapped_column(Numeric)
