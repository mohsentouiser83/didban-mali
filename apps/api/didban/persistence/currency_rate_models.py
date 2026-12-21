"""Persistence models for effective-dated foreign-currency rates (D20)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class FxInvoiceRevaluation(Base):
    __tablename__ = "fx_invoice_revaluations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    sales_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    purchase_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    opening_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    customer_return_id: Mapped[uuid.UUID | None] = _uuid()
    supplier_return_id: Mapped[uuid.UUID | None] = _uuid()
    revalued_on: Mapped[date] = mapped_column(Date)
    currency_code: Mapped[str] = mapped_column(String(3))
    rate_effective_date: Mapped[date] = mapped_column(Date)
    rate_version: Mapped[int] = mapped_column(Integer)
    rate_irr: Mapped[Decimal] = mapped_column(Numeric)
    original_open: Mapped[Decimal] = mapped_column(Numeric)
    before_irr: Mapped[Decimal] = mapped_column(Numeric)
    after_irr: Mapped[Decimal] = mapped_column(Numeric)


class CurrencyRate(Base):
    __tablename__ = "currency_rates"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    currency_code: Mapped[str] = mapped_column(String(3), primary_key=True)
    effective_date: Mapped[date] = mapped_column(Date, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    rate_irr: Mapped[Decimal] = mapped_column(Numeric(30, 10))
    source: Mapped[str] = mapped_column(String(120))
    source_evidence: Mapped[str] = mapped_column(String(500))
    is_manual: Mapped[bool]
    reason: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class CurrencyRateConfirmation(Base):
    __tablename__ = "currency_rate_confirmations"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    currency_code: Mapped[str] = mapped_column(String(3))
    target_date: Mapped[date] = mapped_column(Date)
    rate_effective_date: Mapped[date] = mapped_column(Date)
    rate_version: Mapped[int] = mapped_column(Integer)
    rate_irr: Mapped[Decimal] = mapped_column(Numeric(30, 10))
    proposal: Mapped[bool]
    source: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[str] = mapped_column(String(500))
    reason: Mapped[str] = mapped_column(String(500))
    confirmed_by: Mapped[uuid.UUID] = _uuid()
    confirmed_at: Mapped[datetime] = _created()
