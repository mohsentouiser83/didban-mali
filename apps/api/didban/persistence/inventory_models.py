"""Persist inventory acquisitions from approved purchase receipt journals."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class PurchaseReceiptLayer(Base):
    __tablename__ = "purchase_receipt_layers"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    receipt_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    receipt_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    order_line_id: Mapped[uuid.UUID] = _uuid()
    item_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    document_date: Mapped[date] = mapped_column(Date)
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    value_irr: Mapped[Decimal] = mapped_column(Numeric)
    journal_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
