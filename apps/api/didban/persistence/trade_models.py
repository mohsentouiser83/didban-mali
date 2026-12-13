"""Commercial order drafts and their independently addressable lines."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class TradeOrder(Base):
    __tablename__ = "trade_orders"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(8))
    order_date: Mapped[date] = mapped_column(Date)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    counterparty_name: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10))
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class TradeOrderLine(Base):
    __tablename__ = "trade_order_lines"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    position: Mapped[int] = mapped_column(Integer)
    item_id: Mapped[uuid.UUID] = _uuid()
    item_name: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    unit_price_irr: Mapped[Decimal] = mapped_column(Numeric)
