"""Saved reports, immutable captures, and exact-version approvals."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class StudioReport(Base):
    __tablename__ = "studio_reports"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    owner_id: Mapped[uuid.UUID] = _uuid()
    request_key: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created()
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class StudioReportVersion(Base):
    __tablename__ = "studio_report_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    report_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    captured_branches: Mapped[list[uuid.UUID] | None] = mapped_column(ARRAY(Uuid))
    captured_payroll: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = _created()


class StudioReportApproval(Base):
    __tablename__ = "studio_report_approvals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    report_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()
