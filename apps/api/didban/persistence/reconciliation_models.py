"""Bank statement lines and their explicit matches to posted journal lines."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class BankStatementLine(Base):
    __tablename__ = "bank_statement_lines"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    bank_account_id: Mapped[uuid.UUID] = _uuid()
    value_date: Mapped[date] = mapped_column(Date)
    amount_irr: Mapped[Decimal] = mapped_column(Numeric(26, 0))
    external_id: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12))
    request_key: Mapped[str] = mapped_column(String(200))
    source_workbook_id: Mapped[uuid.UUID | None] = _uuid()
    source_workbook_version: Mapped[int | None] = mapped_column(Integer)
    source_row: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class ReconciliationMatch(Base):
    __tablename__ = "reconciliation_matches"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    statement_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid()
    journal_version: Mapped[int] = mapped_column(Integer)
    journal_position: Mapped[int] = mapped_column(Integer)
    matched_amount_irr: Mapped[Decimal] = mapped_column(Numeric(26, 0))
    note: Mapped[str | None] = mapped_column(String(500))
    matched_by: Mapped[uuid.UUID] = _uuid()
    matched_at: Mapped[datetime] = _created()


class ReconciliationMatchReversal(Base):
    __tablename__ = "reconciliation_match_reversals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    statement_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    reason: Mapped[str] = mapped_column(String(500))
    reversed_by: Mapped[uuid.UUID] = _uuid()
    reversed_at: Mapped[datetime] = _created()


class ReconciliationExplanation(Base):
    __tablename__ = "reconciliation_explanations"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    statement_line_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    reason: Mapped[str] = mapped_column(String(500))
    explained_by: Mapped[uuid.UUID] = _uuid()
    explained_at: Mapped[datetime] = _created()
