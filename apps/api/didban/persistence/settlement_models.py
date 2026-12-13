"""Customer receipts, supplier payments, and their posted invoice allocations."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class Settlement(Base):
    __tablename__ = "settlements"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    direction: Mapped[str] = mapped_column(String(8))
    settlement_date: Mapped[date] = mapped_column(Date)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    instrument_kind: Mapped[str] = mapped_column(String(20))
    instrument_id: Mapped[uuid.UUID] = _uuid()
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    reference: Mapped[str] = mapped_column(String(120))
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class SettlementPosting(Base):
    __tablename__ = "settlement_postings"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    settlement_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid()
    allocated_irr: Mapped[Decimal] = mapped_column(Numeric)
    advance_irr: Mapped[Decimal] = mapped_column(Numeric)
    created_at: Mapped[datetime] = _created()


class SettlementAllocation(Base):
    __tablename__ = "settlement_allocations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    settlement_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    sales_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    purchase_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
