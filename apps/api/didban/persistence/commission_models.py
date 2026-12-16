"""Contract commission terms and their immutable invoice journal effects."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class SalesCommissionTerm(Base):
    __tablename__ = "sales_commission_terms"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    contract_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    contract_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    payee_id: Mapped[uuid.UUID] = _uuid()
    liability_account_id: Mapped[uuid.UUID] = _uuid()
    rate_percent: Mapped[Decimal] = mapped_column(Numeric)
    evidence: Mapped[str] = mapped_column(String(240))
    approved_by: Mapped[uuid.UUID] = _uuid()
    approved_at: Mapped[datetime] = _created()


class SalesCommissionPosting(Base):
    __tablename__ = "sales_commission_postings"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    journal_version: Mapped[int] = mapped_column(Integer)
    invoice_id: Mapped[uuid.UUID] = _uuid()
    contract_id: Mapped[uuid.UUID] = _uuid()
    contract_version: Mapped[int] = mapped_column(Integer)
    as_of: Mapped[date] = mapped_column(Date)
    change_irr: Mapped[Decimal] = mapped_column(Numeric)
    accrued_irr: Mapped[Decimal] = mapped_column(Numeric)
