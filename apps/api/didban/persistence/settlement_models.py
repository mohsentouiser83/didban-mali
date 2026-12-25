"""Customer receipts, supplier payments, and their posted invoice allocations."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Computed, Date, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class OpeningInvoice(Base):
    __tablename__ = "opening_invoices"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    direction: Mapped[str] = mapped_column(String(8))
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    source_journal_id: Mapped[uuid.UUID] = _uuid()
    source_version: Mapped[int] = mapped_column(Integer)
    source_position: Mapped[int] = mapped_column(Integer)
    recognized_on: Mapped[date] = mapped_column(Date)
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    invoice_reference: Mapped[str] = mapped_column(String(120))
    reference_key: Mapped[str] = mapped_column(String(64))
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    currency_code: Mapped[str | None] = mapped_column(String(3))
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    carrying_rate_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    rate_effective_date: Mapped[date | None] = mapped_column(Date)
    rate_version: Mapped[int | None] = mapped_column(Integer)
    rate_source: Mapped[str | None] = mapped_column(String(120))
    rate_confirmation_id: Mapped[uuid.UUID | None] = _uuid()
    evidence: Mapped[str] = mapped_column(String(240))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class Settlement(Base):
    __tablename__ = "settlements"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    direction: Mapped[str] = mapped_column(String(8))
    settlement_date: Mapped[date] = mapped_column(Date)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    counterparty_id: Mapped[uuid.UUID] = _uuid()
    purchase_order_id: Mapped[uuid.UUID | None] = _uuid()
    sales_order_id: Mapped[uuid.UUID | None] = _uuid()
    instrument_kind: Mapped[str] = mapped_column(String(20))
    instrument_id: Mapped[uuid.UUID] = _uuid()
    bank_or_cash_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        Computed(
            "CASE WHEN instrument_kind IN ('bank_account', 'cash_box') THEN instrument_id END",
            persisted=True,
        ),
    )
    treasury_channel_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        Computed(
            "CASE WHEN instrument_kind = 'payment_channel' THEN instrument_id END", persisted=True
        ),
    )
    treasury_check_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        Computed("CASE WHEN instrument_kind = 'check' THEN instrument_id END", persisted=True),
    )
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    bank_fee_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    currency_code: Mapped[str | None] = mapped_column(String(3))
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    settlement_rate_irr: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    settlement_rate_effective_date: Mapped[date | None] = mapped_column(Date)
    settlement_rate_version: Mapped[int | None] = mapped_column(Integer)
    settlement_rate_source: Mapped[str | None] = mapped_column(String(120))
    reference: Mapped[str] = mapped_column(String(120))
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()

    @property
    def linked_order_id(self) -> uuid.UUID | None:
        return self.purchase_order_id or self.sales_order_id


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
    opening_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    carrying_rate_irr: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    settlement_rate_irr: Mapped[Decimal | None] = mapped_column(Numeric(30, 10))
    exchange_difference_irr: Mapped[Decimal | None] = mapped_column(Numeric(26, 0))


class AdvanceApplication(Base):
    __tablename__ = "advance_applications"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    settlement_id: Mapped[uuid.UUID] = _uuid()
    purchase_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    sales_invoice_id: Mapped[uuid.UUID | None] = _uuid()
    document_date: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    original_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    invoice_reduction_irr: Mapped[Decimal | None] = mapped_column(Numeric)
    delivery_journal_id: Mapped[uuid.UUID | None] = _uuid()
    evidence: Mapped[str] = mapped_column(String(240))
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()

    @property
    def invoice_id(self) -> uuid.UUID:
        identity = self.purchase_invoice_id or self.sales_invoice_id
        if identity is None:
            raise RuntimeError("an advance application requires its original invoice")
        return identity
