"""Operational period locks; no closing or opening journal entries."""

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity, Tenant, Versioned


class PeriodLock(Entity, Tenant, Versioned, Base):
    __tablename__ = "period_locks"
    __table_args__ = (
        UniqueConstraint("company_id", "period_id"),
        ForeignKeyConstraint(
            ["company_id", "period_id"], ["financial_periods.company_id", "financial_periods.id"]
        ),
    )
    period_id: Mapped[str] = mapped_column(String(36))
    closed: Mapped[bool] = mapped_column(Boolean, default=False)


class PeriodLockEvent(Entity, Tenant, Base):
    __tablename__ = "period_lock_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "period_id"], ["financial_periods.company_id", "financial_periods.id"]
        ),
    )
    period_id: Mapped[str] = mapped_column(String(36))
    actor_id: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    checklist: Mapped[dict] = mapped_column(JSON)


class JournalRangeLock(Entity, Tenant, Versioned, Base):
    """Date-range or sequence-range finalization lock for journals ('دائم کردن اسناد')."""

    __tablename__ = "journal_range_locks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["company_id", "period_id"], ["financial_periods.company_id", "financial_periods.id"]
        ),
    )
    period_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(20))
    from_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    to_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    from_sequence: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    to_sequence: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    actor_id: Mapped[str] = mapped_column(String(36))
    reason: Mapped[str] = mapped_column(Text)
    unlock_reason: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    unlocked_by: Mapped[str | None] = mapped_column(String(36), nullable=True, default=None)
    unlocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)
