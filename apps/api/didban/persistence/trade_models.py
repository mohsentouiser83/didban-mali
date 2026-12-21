"""Commercial order drafts and their independently addressable lines."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, TypedDict

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class TradeOrder(Base):
    __tablename__ = "trade_orders"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(8))
    is_service: Mapped[bool] = mapped_column(Boolean, default=False)
    order_date: Mapped[date] = mapped_column(Date)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    project_id: Mapped[uuid.UUID | None] = _uuid()
    cost_center_id: Mapped[uuid.UUID | None] = _uuid()
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    counterparty_name: Mapped[str] = mapped_column(String(200))
    sales_channel_id: Mapped[uuid.UUID | None] = _uuid()
    sales_channel_name: Mapped[str | None] = mapped_column(String(200))
    contract_id: Mapped[uuid.UUID | None] = _uuid()
    contract_version: Mapped[int | None] = mapped_column(Integer)
    workbook_import_id: Mapped[uuid.UUID | None] = _uuid()
    workbook_import_version: Mapped[int | None] = mapped_column(Integer)
    workbook_reference: Mapped[str | None] = mapped_column(String(120))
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
    price_rule_id: Mapped[uuid.UUID | None] = _uuid()
    quantity_evidence: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class PurchaseOrderApproval(Base):
    __tablename__ = "purchase_order_approvals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_version: Mapped[int] = mapped_column(Integer)
    order_digest: Mapped[str] = mapped_column(String(64))
    warehouse_id: Mapped[uuid.UUID] = _uuid()
    expected_receipt_date: Mapped[date] = mapped_column(Date)
    approved_by: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()


class PurchaseShipment(Base):
    __tablename__ = "purchase_shipments"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    reference: Mapped[str] = mapped_column(String(120))
    carrier: Mapped[str] = mapped_column(String(200))
    transport_reference: Mapped[str] = mapped_column(String(120))
    opened_on: Mapped[date] = mapped_column(Date)
    evidence: Mapped[str] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(Integer)
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PurchaseShipmentEvent(Base):
    __tablename__ = "purchase_shipment_events"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    shipment_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    occurred_on: Mapped[date] = mapped_column(Date)
    reference: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[str] = mapped_column(String(500))
    receipt_id: Mapped[uuid.UUID | None] = _uuid()
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class SalesOrderConfirmation(Base):
    __tablename__ = "sales_order_confirmations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_version: Mapped[int] = mapped_column(Integer)
    order_digest: Mapped[str] = mapped_column(String(64))
    limit_id: Mapped[uuid.UUID | None] = _uuid()
    basis: Mapped[dict[str, Any]] = mapped_column(JSONB)
    exception_reason: Mapped[str | None] = mapped_column(String(500))
    approved_by: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()


class PurchaseRequisition(Base):
    __tablename__ = "purchase_requisitions"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    policy_id: Mapped[uuid.UUID] = _uuid()
    policy_version: Mapped[int] = mapped_column(Integer)
    order_date: Mapped[date] = mapped_column(Date)
    basis: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    preview_digest: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)
    request_key: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
    reviewed_by: Mapped[uuid.UUID | None] = _uuid()
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_digest: Mapped[str | None] = mapped_column(String(64))
    dismissal_reason: Mapped[str | None] = mapped_column(String(500))
    purchase_order_id: Mapped[uuid.UUID | None] = _uuid()
    selected_quote_id: Mapped[uuid.UUID | None] = _uuid()
    quote_comparison_digest: Mapped[str | None] = mapped_column(String(64))
    quote_selection_reason: Mapped[str | None] = mapped_column(String(500))


class PurchaseSupplierQuote(Base):
    __tablename__ = "purchase_supplier_quotes"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    requisition_id: Mapped[uuid.UUID] = _uuid()
    supplier_id: Mapped[uuid.UUID] = _uuid()
    supplier_name: Mapped[str] = mapped_column(String(200))
    reference: Mapped[str] = mapped_column(String(120))
    quoted_on: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date] = mapped_column(Date)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date)
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    unit_price_irr: Mapped[Decimal] = mapped_column(Numeric)
    evidence: Mapped[str] = mapped_column(String(500))
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class QuoteLine(TypedDict):
    item_id: str
    quantity: str
    unit_price_irr: str
    price_rule_id: str | None


class SalesQuote(Base):
    __tablename__ = "sales_quotes"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    customer_id: Mapped[uuid.UUID] = _uuid()
    quoted_on: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date] = mapped_column(Date)
    lines: Mapped[list[QuoteLine]] = mapped_column(JSONB)
    request_key: Mapped[str] = mapped_column(String(120))
    digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class SalesQuoteConversion(Base):
    __tablename__ = "sales_quote_conversions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    quote_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_id: Mapped[uuid.UUID] = _uuid()
    quote_digest: Mapped[str] = mapped_column(String(64))
    order_date: Mapped[date] = mapped_column(Date)
    acceptance_evidence: Mapped[str] = mapped_column(String(500))
    approved_by: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()
