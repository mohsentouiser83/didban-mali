"""Immutable purchase budget versions, approvals, and order decisions."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Integer, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class PurchaseBudget(Base):
    __tablename__ = "purchase_budgets"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger)
    branch_id: Mapped[uuid.UUID | None] = _uuid()
    project_id: Mapped[uuid.UUID | None] = _uuid()
    cost_center_id: Mapped[uuid.UUID | None] = _uuid()


class PurchaseBudgetVersion(Base):
    __tablename__ = "purchase_budget_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    budget_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    limit_irr: Mapped[Decimal] = mapped_column(Numeric(24, 0))
    overrun_policy: Mapped[str] = mapped_column(String(20))
    evidence: Mapped[str] = mapped_column(String(500))
    digest: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class PurchaseBudgetApproval(Base):
    __tablename__ = "purchase_budget_approvals"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    budget_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    approved_by: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()


class PurchaseBudgetOrderDecision(Base):
    __tablename__ = "purchase_budget_order_decisions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    order_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    budget_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    budget_version: Mapped[int] = mapped_column(Integer)
    actual_irr: Mapped[Decimal] = mapped_column(Numeric)
    committed_irr: Mapped[Decimal] = mapped_column(Numeric)
    order_commitment_irr: Mapped[Decimal] = mapped_column(Numeric)
    available_after_irr: Mapped[Decimal] = mapped_column(Numeric)
    exception_reason: Mapped[str | None] = mapped_column(String(500))
