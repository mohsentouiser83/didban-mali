"""Persistence models for shared company registers."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Computed, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, query_expression

from didban.persistence.base import Base, _created, _uuid


class CompanyCurrency(Base):
    __tablename__ = "company_currencies"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    default_rate_source: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()


class MeasurementUnit(Base):
    __tablename__ = "measurement_units"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(40))
    parent_id: Mapped[uuid.UUID | None] = _uuid()
    base_quantity: Mapped[Decimal | None] = mapped_column(Numeric)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class MasterDataRecord(Base):
    __tablename__ = "master_data_records"

    counterparty_role: Mapped[str | None] = query_expression()

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    parent_warehouse_id: Mapped[uuid.UUID | None] = _uuid()
    currency_code: Mapped[str | None] = mapped_column(String(3))
    foreign_currency_code: Mapped[str | None] = mapped_column(
        String(3), Computed("nullif(currency_code, 'IRR')", persisted=True)
    )
    unit: Mapped[str | None] = mapped_column(String(40))
    secondary_unit: Mapped[str | None] = mapped_column(String(40))
    tax_item_id: Mapped[str | None] = mapped_column(String(13))
    vat_percent: Mapped[Decimal | None] = mapped_column(Numeric)
    bank_account_number: Mapped[str | None] = mapped_column(String(80))
    bank_iban: Mapped[str | None] = mapped_column(String(34))
    bank_account_type: Mapped[str | None] = mapped_column(String(12))
    is_service: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class CounterpartyCommercialProfile(Base):
    __tablename__ = "counterparty_commercial_profiles"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    counterparty_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    role: Mapped[str] = mapped_column(String(12))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class OpeningBalanceInput(Base):
    __tablename__ = "opening_balance_inputs"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(Integer, primary_key=True)
    record_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    receivable_irr: Mapped[Decimal | None] = mapped_column(Numeric(24, 0))
    payable_irr: Mapped[Decimal | None] = mapped_column(Numeric(24, 0))
    reference: Mapped[str] = mapped_column(String(200))
    updated_by: Mapped[uuid.UUID] = _uuid()
    updated_at: Mapped[datetime] = _created()
