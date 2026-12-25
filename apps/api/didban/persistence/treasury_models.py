"""Persistence mappings for treasury transfers between own cash boxes and banks (D39)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class TreasuryTransfer(Base):
    __tablename__ = "treasury_transfers"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    transfer_date: Mapped[date] = mapped_column(Date)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    source_kind: Mapped[str] = mapped_column(String(20))
    source_id: Mapped[uuid.UUID] = _uuid()
    destination_kind: Mapped[str] = mapped_column(String(20))
    destination_id: Mapped[uuid.UUID] = _uuid()
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    reference: Mapped[str] = mapped_column(String(120))
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    replaces_transfer_id: Mapped[uuid.UUID | None] = _uuid()
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class TreasuryPosting(Base):
    __tablename__ = "treasury_postings"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    transfer_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    stage: Mapped[str] = mapped_column(String(8), primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid()
    posting_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()


class TreasuryTransferReversal(Base):
    __tablename__ = "treasury_transfer_reversals"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    transfer_id: Mapped[uuid.UUID] = _uuid()
    document_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(240))
    dispatch_reversal_id: Mapped[uuid.UUID] = _uuid()
    receipt_reversal_id: Mapped[uuid.UUID] = _uuid()
    request_key: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class TreasuryDocument(Base):
    __tablename__ = "treasury_documents"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(24))
    transfer_id: Mapped[uuid.UUID | None] = _uuid()
    scope_id: Mapped[uuid.UUID] = _uuid()
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    document_date: Mapped[date] = mapped_column(Date)
    reference: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[str] = mapped_column(String(240))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    request_key: Mapped[str] = mapped_column(String(200))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class TreasuryChannel(Base):
    __tablename__ = "treasury_channels"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(10))
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    clearing_account_id: Mapped[uuid.UUID] = _uuid()
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class TreasuryChannelReceipt(Base):
    __tablename__ = "treasury_channel_receipts"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    channel_id: Mapped[uuid.UUID] = _uuid()
    journal_id: Mapped[uuid.UUID] = _uuid()
    journal_version: Mapped[int] = mapped_column(Integer)
    journal_position: Mapped[int] = mapped_column(Integer)
    receipt_date: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)
    reference: Mapped[str] = mapped_column(String(120))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class TreasuryPayoutAllocation(Base):
    __tablename__ = "treasury_payout_allocations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    document_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    receipt_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    channel_id: Mapped[uuid.UUID] = _uuid()
    amount_irr: Mapped[Decimal] = mapped_column(Numeric)


class TreasuryChannelReceiptVoid(Base):
    __tablename__ = "treasury_channel_receipt_voids"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    receipt_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    channel_id: Mapped[uuid.UUID] = _uuid()
    reason: Mapped[str] = mapped_column(String(240))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
