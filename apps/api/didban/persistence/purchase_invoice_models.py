"""Posted purchase invoice obligations and their receipt allocations."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class PurchaseInvoicePayable(Base):
    __tablename__ = "purchase_invoice_payables"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_id: Mapped[uuid.UUID] = _uuid()
    supplier_id: Mapped[uuid.UUID] = _uuid()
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
    created_at: Mapped[datetime] = _created()


class PurchaseInvoiceAllocation(Base):
    __tablename__ = "purchase_invoice_allocations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    receipt_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    cleared_irr: Mapped[Decimal] = mapped_column(Numeric)


class PurchaseReturnPosting(Base):
    __tablename__ = "purchase_return_postings"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    return_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    invoice_id: Mapped[uuid.UUID] = _uuid()
    invoice_line_id: Mapped[uuid.UUID] = _uuid()
    receipt_line_id: Mapped[uuid.UUID | None] = _uuid()
    original_layer_id: Mapped[uuid.UUID | None] = _uuid()
    journal_id: Mapped[uuid.UUID] = _uuid()
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    payable_reduction_irr: Mapped[Decimal] = mapped_column(Numeric)
    supplier_claim_irr: Mapped[Decimal] = mapped_column(Numeric)
    inventory_cost_irr: Mapped[Decimal] = mapped_column(Numeric)
    service_cost_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    credit_original_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    credit_currency_code: Mapped[str | None] = mapped_column(String(3))
    credit_rate_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    credit_rate_date: Mapped[date | None] = mapped_column(Date)
    credit_rate_version: Mapped[int | None] = mapped_column(Integer)
    exchange_difference_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
    vat_cost_reallocation_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
    landed_expense_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
    landed_claim_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
    linked_freight_expense_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
    linked_freight_claim_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
    price_difference_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
    vat_irr: Mapped[Decimal] = mapped_column(Numeric, server_default=text("0"))
