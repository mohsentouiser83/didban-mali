"""Approved cash balance evidence and operating cash floor versions."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class CashBalanceVerification(Base):
    __tablename__ = "cash_balance_verifications"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    instrument_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    balance_date: Mapped[date] = mapped_column(Date, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_kind: Mapped[str] = mapped_column(String(20))
    account_id: Mapped[uuid.UUID] = _uuid()
    balance_irr: Mapped[Decimal] = mapped_column(Numeric)
    restricted_irr: Mapped[Decimal] = mapped_column(Numeric)
    evidence: Mapped[str] = mapped_column(String(240))
    verified_by: Mapped[uuid.UUID] = _uuid()
    verified_at: Mapped[datetime] = _created()


class OperatingCashFloor(Base):
    __tablename__ = "operating_cash_floor_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    floor_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    set_by: Mapped[uuid.UUID] = _uuid()
    set_at: Mapped[datetime] = _created()


class CashForecastSnapshot(Base):
    __tablename__ = "cash_forecast_snapshots"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    as_of: Mapped[date] = mapped_column(Date)
    request_key: Mapped[str] = mapped_column(String(120))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
