"""Finance automation schedules and append-only execution history."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class FinanceAutomationRule(Base):
    __tablename__ = "finance_automation_rules"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    owner_id: Mapped[uuid.UUID] = _uuid()
    request_key: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB)
    first_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    interval_days: Mapped[int | None] = mapped_column(Integer)


class FinanceAutomationRun(Base):
    __tablename__ = "finance_automation_runs"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    rule_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    rule_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    status: Mapped[str] = mapped_column(String(12))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()
