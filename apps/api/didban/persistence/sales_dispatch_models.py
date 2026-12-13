"""Recognized sales deliveries and their immutable FIFO stock issues."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class SalesDispatchPosted(Base):
    __tablename__ = "sales_dispatch_postings"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    dispatch_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_id: Mapped[uuid.UUID] = _uuid()
    customer_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    document_date: Mapped[date] = mapped_column(Date)
    journal_id: Mapped[uuid.UUID] = _uuid()
    revenue_irr: Mapped[Decimal] = mapped_column(Numeric)
    cost_irr: Mapped[Decimal] = mapped_column(Numeric)
    created_at: Mapped[datetime] = _created()


class SalesDispatchLine(Base):
    __tablename__ = "sales_dispatch_lines"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    dispatch_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    dispatch_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    order_line_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    revenue_irr: Mapped[Decimal] = mapped_column(Numeric)
    cost_irr: Mapped[Decimal] = mapped_column(Numeric)


class SalesDispatchAllocation(Base):
    __tablename__ = "sales_dispatch_allocations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    dispatch_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    receipt_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    cost_irr: Mapped[Decimal] = mapped_column(Numeric)
