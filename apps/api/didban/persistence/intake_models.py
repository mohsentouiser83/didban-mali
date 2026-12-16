"""Private invoice evidence with append-only extraction and review versions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class InvoiceIntakeSource(Base):
    __tablename__ = "invoice_intake_sources"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    owner_id: Mapped[uuid.UUID] = _uuid()
    trade_kind: Mapped[str] = mapped_column(String(8))
    media_type: Mapped[str] = mapped_column(String(120))
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(160))
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class InvoiceIntakeVersion(Base):
    __tablename__ = "invoice_intake_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    source_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    actor_id: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
