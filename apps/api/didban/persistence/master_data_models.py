"""Persistence models for shared company registers."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Computed, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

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


class MasterDataRecord(Base):
    __tablename__ = "master_data_records"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    currency_code: Mapped[str | None] = mapped_column(String(3))
    foreign_currency_code: Mapped[str | None] = mapped_column(
        String(3), Computed("nullif(currency_code, 'IRR')", persisted=True)
    )
    unit: Mapped[str | None] = mapped_column(String(40))
    is_active: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()
