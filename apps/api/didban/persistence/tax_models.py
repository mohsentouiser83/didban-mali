"""VAT rule versions and append-only fiscal comparison evidence."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class VatRuleVersion(Base):
    __tablename__ = "vat_rule_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    item_id: Mapped[uuid.UUID] = _uuid()
    direction: Mapped[str] = mapped_column(String(8))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_through: Mapped[date] = mapped_column(Date)
    version: Mapped[int] = mapped_column(Integer)
    treatment: Mapped[str] = mapped_column(String(12))
    rate_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    source_authority: Mapped[str] = mapped_column(String(160))
    source_reference: Mapped[str] = mapped_column(String(240))
    source_issued_on: Mapped[date] = mapped_column(Date)
    scope_evidence: Mapped[str] = mapped_column(String(500))
    digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class VatRuleApproval(Base):
    __tablename__ = "vat_rule_approvals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    rule_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    approved_by: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()


class FiscalInvoiceComparison(Base):
    __tablename__ = "fiscal_invoice_comparisons"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    direction: Mapped[str] = mapped_column(String(8))
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    fiscal_id: Mapped[str] = mapped_column(String(22))
    subject: Mapped[str] = mapped_column(String(12))
    reference_fiscal_id: Mapped[str | None] = mapped_column(String(22))
    source_sha256: Mapped[str] = mapped_column(String(64))
    source_row: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer)
    supersedes_id: Mapped[uuid.UUID | None] = _uuid()
    request_digest: Mapped[str] = mapped_column(String(64))
    observed: Mapped[dict[str, Any]] = mapped_column(JSONB)
    invoice_id: Mapped[uuid.UUID | None] = _uuid()
    journal_id: Mapped[uuid.UUID | None] = _uuid()
    journal_version: Mapped[int | None] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
