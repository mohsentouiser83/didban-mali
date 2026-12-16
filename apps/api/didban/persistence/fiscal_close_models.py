"""Persist immutable links between approved closes and their opening drafts."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Integer, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class FiscalCarryforward(Base):
    __tablename__ = "fiscal_carryforwards"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    closing_journal_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    opening_journal_id: Mapped[uuid.UUID | None] = _uuid()
    source_year: Mapped[int] = mapped_column(SmallInteger)
    target_year: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = _created()


class FiscalCloseCase(Base):
    __tablename__ = "fiscal_close_cases"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger)
    control: Mapped[str] = mapped_column(String(32))
    evidence_key: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class FiscalCloseCaseEvent(Base):
    __tablename__ = "fiscal_close_case_events"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    case_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_membership_id: Mapped[uuid.UUID] = _uuid()
    status: Mapped[str] = mapped_column(String(12))
    note: Mapped[str] = mapped_column(String(500))
    actor_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
