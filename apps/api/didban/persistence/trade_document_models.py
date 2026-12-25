"""Order-linked draft inventory documents, invoices, and quantity matches."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class TradeDocument(Base):
    __tablename__ = "trade_documents"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    document_type: Mapped[str] = mapped_column(String(10))
    document_date: Mapped[date] = mapped_column(Date)
    warehouse_id: Mapped[uuid.UUID | None] = _uuid()
    warehouse_name: Mapped[str] = mapped_column(String(200))
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10))
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
    currency_code: Mapped[str | None] = mapped_column(String(3))
    rate_effective_date: Mapped[date | None] = mapped_column(Date)
    rate_version: Mapped[int | None] = mapped_column(Integer)
    rate_irr: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    rate_source: Mapped[str | None] = mapped_column(String(120))
    original_currency_amount: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))


class PurchaseInvoiceWithdrawal(Base):
    __tablename__ = "purchase_invoice_withdrawals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    reason: Mapped[str] = mapped_column(String(500))
    withdrawn_by: Mapped[uuid.UUID] = _uuid()
    withdrawn_at: Mapped[datetime] = _created()


class TradeDocumentLine(Base):
    __tablename__ = "trade_document_lines"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    document_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    document_type: Mapped[str] = mapped_column(String(10))
    warehouse_id: Mapped[uuid.UUID | None] = _uuid()
    order_line_id: Mapped[uuid.UUID] = _uuid()
    service_account_id: Mapped[uuid.UUID | None] = _uuid()
    lot_id: Mapped[uuid.UUID | None] = _uuid()
    position: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    unit_price_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    unit_price_currency: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    unit_discount: Mapped[Decimal | None] = mapped_column(Numeric)


class TradeDocumentMatch(Base):
    __tablename__ = "trade_document_matches"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    order_line_id: Mapped[uuid.UUID] = _uuid()
    invoice_line_id: Mapped[uuid.UUID] = _uuid()
    movement_line_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
