"""Fixed asset accounting records and depreciation identities."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class FixedAssetCategory(Base):
    __tablename__ = "fixed_asset_categories"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    cost_account_id: Mapped[uuid.UUID] = _uuid()
    accumulated_account_id: Mapped[uuid.UUID | None] = _uuid()
    expense_account_id: Mapped[uuid.UUID | None] = _uuid()
    life_days: Mapped[int | None] = mapped_column(Integer)
    depreciation_method: Mapped[str | None] = mapped_column(String(24))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class FixedAssetPurchaseUnit(Base):
    __tablename__ = "fixed_asset_purchase_units"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid()
    invoice_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    unit_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_journal_id: Mapped[uuid.UUID] = _uuid()
    source_version: Mapped[int] = mapped_column(Integer)
    cost_position: Mapped[int] = mapped_column(Integer)
    proposed_cost_irr: Mapped[Decimal] = mapped_column(Numeric)


class FixedAsset(Base):
    __tablename__ = "fixed_assets"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    category_id: Mapped[uuid.UUID] = _uuid()
    purchase_line_id: Mapped[uuid.UUID | None] = _uuid()
    purchase_unit: Mapped[int | None] = mapped_column(Integer)
    parent_asset_id: Mapped[uuid.UUID | None] = _uuid()
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    serial_number: Mapped[str | None] = mapped_column(String(120))
    location: Mapped[str] = mapped_column(String(200))
    custodian: Mapped[str | None] = mapped_column(String(200))
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    acquired_on: Mapped[date] = mapped_column(Date)
    recognized_on: Mapped[date] = mapped_column(Date)
    basis: Mapped[str] = mapped_column(String(10))
    source_journal_id: Mapped[uuid.UUID] = _uuid()
    source_version: Mapped[int] = mapped_column(Integer)
    cost_position: Mapped[int] = mapped_column(Integer)
    accumulated_position: Mapped[int | None] = mapped_column(Integer)
    cost_irr: Mapped[Decimal] = mapped_column(Numeric)
    opening_accumulated_irr: Mapped[Decimal] = mapped_column(Numeric)
    evidence: Mapped[str] = mapped_column(String(240))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class FixedAssetService(Base):
    __tablename__ = "fixed_asset_services"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    asset_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    in_service_on: Mapped[date] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String(24))
    life_days: Mapped[int | None] = mapped_column(Integer)
    expected_units: Mapped[Decimal | None] = mapped_column(Numeric)
    residual_irr: Mapped[Decimal] = mapped_column(Numeric)
    evidence: Mapped[str] = mapped_column(String(240))
    recorded_by: Mapped[uuid.UUID] = _uuid()
    recorded_at: Mapped[datetime] = _created()


class FixedAssetProduction(Base):
    __tablename__ = "fixed_asset_production"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    asset_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(Integer, primary_key=True)
    fiscal_month: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    units: Mapped[Decimal] = mapped_column(Numeric)
    evidence: Mapped[str] = mapped_column(String(240))
    recorded_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class FixedAssetDepreciation(Base):
    __tablename__ = "fixed_asset_depreciations"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    asset_id: Mapped[uuid.UUID] = _uuid()
    fiscal_year: Mapped[int] = mapped_column(Integer)
    fiscal_month: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class FixedAssetImpairment(Base):
    __tablename__ = "fixed_asset_impairments"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_version: Mapped[int] = mapped_column(Integer)
    asset_id: Mapped[uuid.UUID] = _uuid()
    effective_on: Mapped[date] = mapped_column(Date)
    contra_account_id: Mapped[uuid.UUID] = _uuid()
    change_irr: Mapped[Decimal] = mapped_column(Numeric)
    impairment_irr: Mapped[Decimal] = mapped_column(Numeric)
    accumulated_depreciation_irr: Mapped[Decimal] = mapped_column(Numeric)
    current_depreciation_irr: Mapped[Decimal] = mapped_column(Numeric)
    carrying_irr: Mapped[Decimal] = mapped_column(Numeric)
    residual_irr: Mapped[Decimal] = mapped_column(Numeric)


class FixedAssetRetirement(Base):
    __tablename__ = "fixed_asset_retirements"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    asset_id: Mapped[uuid.UUID] = _uuid()
    retired_on: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(240))
    evidence: Mapped[str] = mapped_column(String(240))
    proceeds_irr: Mapped[Decimal] = mapped_column(Numeric, server_default="0")
    instrument_kind: Mapped[str | None] = mapped_column(String(20))
    instrument_id: Mapped[uuid.UUID | None] = _uuid()
    recorded_by: Mapped[uuid.UUID] = _uuid()
    recorded_at: Mapped[datetime] = _created()


class FixedAssetCustody(Base):
    __tablename__ = "fixed_asset_custody"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    asset_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    moved_on: Mapped[date] = mapped_column(Date)
    location: Mapped[str] = mapped_column(String(200))
    custodian: Mapped[str | None] = mapped_column(String(200))
    evidence: Mapped[str] = mapped_column(String(240))
    recorded_by: Mapped[uuid.UUID] = _uuid()
    recorded_at: Mapped[datetime] = _created()
