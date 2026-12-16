"""One scheduled delivery of a fixed report version to a company member."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class ReportDelivery(Base):
    __tablename__ = "report_deliveries"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    report_id: Mapped[uuid.UUID] = _uuid()
    report_version: Mapped[int] = mapped_column(Integer)
    report_digest: Mapped[str] = mapped_column(String(64))
    recipient_membership_id: Mapped[uuid.UUID] = _uuid()
    requested_by: Mapped[uuid.UUID] = _uuid()
    request_key: Mapped[str] = mapped_column(String(120))
    channel: Mapped[str] = mapped_column(String(10))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    provider_request_id: Mapped[uuid.UUID] = _uuid()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
