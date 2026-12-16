"""Finance work items and their immutable outcome and assignment history."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class FinanceWorkCase(Base):
    __tablename__ = "finance_work_cases"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class FinanceWorkEvent(Base):
    __tablename__ = "finance_work_events"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    case_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_membership_id: Mapped[uuid.UUID] = _uuid()
    due_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12))
    note: Mapped[str] = mapped_column(String(500))
    observed_irr: Mapped[Decimal | None] = mapped_column(Numeric(38, 0))
    actor_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
