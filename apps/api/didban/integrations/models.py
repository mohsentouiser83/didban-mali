"""Durable provider request identities and append-only execution history."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class ProviderRequest(Base):
    __tablename__ = "provider_requests"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    connection_id: Mapped[uuid.UUID] = _uuid()
    family: Mapped[str] = mapped_column(String(20))
    operation: Mapped[str] = mapped_column(String(20))
    intent_key: Mapped[str] = mapped_column(String(120))
    payload_digest: Mapped[str] = mapped_column(String(64))
    requested_by: Mapped[uuid.UUID] = _uuid()
    permission_module: Mapped[str] = mapped_column(String(40))
    permission_action: Mapped[str] = mapped_column(String(20))
    current_version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class ProviderRequestEvent(Base):
    __tablename__ = "provider_request_events"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    request_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(60))
    reference: Mapped[str | None] = mapped_column(String(160))
    inference_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
