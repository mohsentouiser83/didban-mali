"""Persistence declarations for private workbook evidence and versioned interpretations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _created, _uuid


class WorkbookImport(Base):
    __tablename__ = "workbook_imports"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(40))
    mode: Mapped[str] = mapped_column(String(10))
    filename: Mapped[str] = mapped_column(String(160))
    storage_key: Mapped[str] = mapped_column(String(160))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    requested_by: Mapped[uuid.UUID] = _uuid()
    current_version: Mapped[int] = mapped_column(Integer)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class WorkbookImportVersion(Base):
    __tablename__ = "workbook_import_versions"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    import_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()
