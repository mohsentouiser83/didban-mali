"""Company-scoped check registers and immutable cancellation evidence."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class Checkbook(Base):
    __tablename__ = "treasury_checkbooks"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    bank_account_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    reference: Mapped[str] = mapped_column(String(120))
    first_leaf: Mapped[int] = mapped_column(BigInteger)
    last_leaf: Mapped[int] = mapped_column(BigInteger)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class TreasuryCheck(Base):
    __tablename__ = "treasury_checks"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    checkbook_id: Mapped[uuid.UUID | None] = _uuid()
    leaf_number: Mapped[int | None] = mapped_column(BigInteger)
    replaces_check_id: Mapped[uuid.UUID | None] = _uuid()
    direction: Mapped[str] = mapped_column(String(8))
    reference: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[str] = mapped_column(String(240))
    instrument_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    opening_journal_id: Mapped[uuid.UUID | None] = _uuid()
    opening_version: Mapped[int | None] = mapped_column(Integer)
    opening_position: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class CheckCancellation(Base):
    __tablename__ = "treasury_check_cancellations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    check_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    reason: Mapped[str] = mapped_column(String(240))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
