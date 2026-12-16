"""Private assistant threads and append-only processing evidence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class AssistantThread(Base):
    __tablename__ = "assistant_threads"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    owner_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class AssistantRequest(Base):
    __tablename__ = "assistant_requests"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    thread_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    request_key: Mapped[str] = mapped_column(String(120))
    request_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()


class AssistantRequestEvent(Base):
    __tablename__ = "assistant_request_events"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    thread_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    request_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str | None] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(12))
    intent: Mapped[dict[str, Any]] = mapped_column(JSONB)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = _created()
