"""Persistence mappings for journals and their append-only evidence."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Integer, Numeric, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class Journal(Base):
    __tablename__ = "journals"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(12))
    current_version: Mapped[int] = mapped_column(Integer)
    source_id: Mapped[uuid.UUID | None] = _uuid()
    purchase_receipt_id: Mapped[uuid.UUID | None] = _uuid()
    purchase_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    sales_dispatch_id: Mapped[uuid.UUID | None] = _uuid()
    sales_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    sales_return_id: Mapped[uuid.UUID | None] = _uuid()
    purchase_return_id: Mapped[uuid.UUID | None] = _uuid()
    settlement_id: Mapped[uuid.UUID | None] = _uuid()
    advance_application_id: Mapped[uuid.UUID | None] = _uuid()
    purchase_cost_id: Mapped[uuid.UUID | None] = _uuid()
    stocktake_id: Mapped[uuid.UUID | None] = _uuid()
    treasury_dispatch_id: Mapped[uuid.UUID | None] = _uuid()
    treasury_receipt_id: Mapped[uuid.UUID | None] = _uuid()
    treasury_document_id: Mapped[uuid.UUID | None] = _uuid()
    payroll_slip_id: Mapped[uuid.UUID | None] = _uuid()
    payroll_payment_id: Mapped[uuid.UUID | None] = _uuid()
    fixed_asset_depreciation_id: Mapped[uuid.UUID | None] = _uuid()
    fixed_asset_retirement_id: Mapped[uuid.UUID | None] = _uuid()
    template_origin_id: Mapped[uuid.UUID | None] = _uuid()
    reverses_id: Mapped[uuid.UUID | None] = _uuid()
    replaces_id: Mapped[uuid.UUID | None] = _uuid()
    number: Mapped[str | None] = mapped_column(String(30))
    sequence: Mapped[int | None] = mapped_column(BigInteger)
    posted_period_version: Mapped[int | None] = mapped_column(Integer)
    posted_month_version: Mapped[int | None] = mapped_column(Integer)
    approval: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    posted_by: Mapped[uuid.UUID | None] = _uuid()
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class JournalVersion(Base):
    __tablename__ = "journal_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
    document_date: Mapped[date] = mapped_column(Date)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    description: Mapped[str] = mapped_column(String(500))
    correction_reason: Mapped[str | None] = mapped_column(String(500))
    replacement_description: Mapped[str | None] = mapped_column(String(500))
    prior_year_treatment: Mapped[str | None] = mapped_column(String(30))
    treatment_reason: Mapped[str | None] = mapped_column(String(500))
    is_opening: Mapped[bool] = mapped_column(Boolean)
    is_confidential: Mapped[bool] = mapped_column(Boolean)
    display_unit: Mapped[str] = mapped_column(String(3))
    settings_version: Mapped[int] = mapped_column(Integer)
    template: Mapped[dict[str, Any]] = mapped_column(JSONB)
    operation: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    rate_effective_date: Mapped[date | None] = mapped_column(Date)
    rate_version: Mapped[int | None] = mapped_column(Integer)
    rate_irr: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    rate_source: Mapped[str | None] = mapped_column(String(120))
    original_currency_amount: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    policy_version: Mapped[str] = mapped_column(String(40))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class JournalLine(Base):
    __tablename__ = "journal_lines"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    is_replacement: Mapped[bool] = mapped_column(Boolean, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[uuid.UUID] = _uuid()
    account_code: Mapped[str] = mapped_column(String(5))
    account_title: Mapped[str] = mapped_column(String(200))
    normal_balance: Mapped[str] = mapped_column(String(6))
    side: Mapped[str] = mapped_column(String(6))
    amount: Mapped[str] = mapped_column(String(32))
    unit: Mapped[str] = mapped_column(String(5))
    amount_irr: Mapped[Decimal] = mapped_column(Numeric(26, 0))
    description: Mapped[str | None] = mapped_column(String(500))
    amount_currency: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    detail1_id: Mapped[uuid.UUID | None] = _uuid()
    detail2_id: Mapped[uuid.UUID | None] = _uuid()
    project_id: Mapped[uuid.UUID | None] = _uuid()
    cost_center_id: Mapped[uuid.UUID | None] = _uuid()
    sales_channel_id: Mapped[uuid.UUID | None] = _uuid()
    detail1_label: Mapped[str | None] = mapped_column(String(240))
    detail2_label: Mapped[str | None] = mapped_column(String(240))
    project_label: Mapped[str | None] = mapped_column(String(240))
    cost_center_label: Mapped[str | None] = mapped_column(String(240))
    sales_channel_label: Mapped[str | None] = mapped_column(String(240))
