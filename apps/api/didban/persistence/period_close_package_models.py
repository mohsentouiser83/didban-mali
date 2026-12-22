"""Fixed period-close packages and independent report approval evidence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Integer, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class PeriodClosePackage(Base):
    __tablename__ = "period_close_packages"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    period_version: Mapped[int] = mapped_column(Integer)
    request_key: Mapped[str] = mapped_column(String(120))
    digest: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PeriodClosePackageJournal(Base):
    __tablename__ = "period_close_package_journals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    package_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_version: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(12))


class PeriodClosePackageApproval(Base):
    __tablename__ = "period_close_package_approvals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    package_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    approved_digest: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid()
    role: Mapped[str | None] = mapped_column(String(20))
    permission_source: Mapped[str] = mapped_column(String(20))
    approved_at: Mapped[datetime] = _created()
