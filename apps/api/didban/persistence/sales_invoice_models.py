"""Posted customer receivables and their allocations to delivered sales."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class SalesInvoiceReceivable(Base):
    __tablename__ = "sales_invoice_receivables"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_id: Mapped[uuid.UUID] = _uuid()
    customer_id: Mapped[uuid.UUID] = _uuid()
    journal_id: Mapped[uuid.UUID] = _uuid()
    invoice_reference: Mapped[str] = mapped_column(String(120))
    reference_key: Mapped[str] = mapped_column(String(64))
    due_date: Mapped[date | None] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    currency_code: Mapped[str | None] = mapped_column(String(3))
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    carrying_rate_irr: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    rate_effective_date: Mapped[date | None] = mapped_column(Date)
    rate_version: Mapped[int | None] = mapped_column(Integer)
    rate_source: Mapped[str | None] = mapped_column(String(120))
    billing_timing: Mapped[str] = mapped_column(String(16), server_default=text("'after_delivery'"))
    created_at: Mapped[datetime] = _created()


class CustomerPaymentPromise(Base):
    __tablename__ = "customer_payment_promises"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    promised_on: Mapped[date | None] = mapped_column(Date)
    currency_code: Mapped[str] = mapped_column(String(3))
    promised_amount: Mapped[Decimal | None] = mapped_column(Numeric(48, 10))
    open_at_capture_amount: Mapped[Decimal | None] = mapped_column(Numeric(48, 10))
    evidence: Mapped[str] = mapped_column(String(500))
    recorded_by: Mapped[uuid.UUID] = _uuid()
    recorded_at: Mapped[datetime] = _created()


class SalesInvoiceAllocation(Base):
    __tablename__ = "sales_invoice_allocations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    dispatch_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    cleared_irr: Mapped[Decimal] = mapped_column(Numeric)
    discount_irr: Mapped[Decimal] = mapped_column(Numeric, server_default="0")


class SalesReturnPosting(Base):
    __tablename__ = "sales_return_postings"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    return_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid()
    invoice_line_id: Mapped[uuid.UUID] = _uuid()
    dispatch_line_id: Mapped[uuid.UUID] = _uuid()
    original_movement_id: Mapped[uuid.UUID] = _uuid()
    original_layer_id: Mapped[uuid.UUID] = _uuid()
    journal_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    receivable_reduction_irr: Mapped[Decimal] = mapped_column(Numeric)
    customer_credit_irr: Mapped[Decimal] = mapped_column(Numeric)
    restored_cost_irr: Mapped[Decimal] = mapped_column(Numeric)
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    original_sale_value_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    credit_original_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    credit_currency_code: Mapped[str | None] = mapped_column(String(3))
    credit_rate_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    credit_rate_date: Mapped[date | None] = mapped_column(Date)
    credit_rate_version: Mapped[int | None] = mapped_column(Integer)
    vat_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))

    @property
    def sale_value_irr(self) -> Decimal:
        if self.original_sale_value_irr is not None:
            return self.original_sale_value_irr
        return self.receivable_reduction_irr + self.customer_credit_irr - self.vat_irr


class SalesInvoiceDeliveryObligation(Base):
    __tablename__ = "sales_invoice_delivery_obligations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid()
    order_id: Mapped[uuid.UUID] = _uuid()
    order_line_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    discount_irr: Mapped[Decimal] = mapped_column(Numeric, server_default="0")
    account_id: Mapped[uuid.UUID] = _uuid()


class SalesInvoiceDeliveryAllocation(Base):
    __tablename__ = "sales_invoice_delivery_allocations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    dispatch_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    relieved_irr: Mapped[Decimal] = mapped_column(Numeric)
    discount_irr: Mapped[Decimal] = mapped_column(Numeric, server_default="0")
