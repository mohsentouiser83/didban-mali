"""One-time bot pairing challenges and revocable private-chat bindings."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from didban.persistence.base import Base, _uuid


class MessengerPairing(Base):
    __tablename__ = "messenger_pairings"

    company_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    user_id: Mapped[uuid.UUID] = _uuid()
    channel: Mapped[str] = mapped_column(String(10))
    challenge_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    chat_id: Mapped[str | None] = mapped_column(String(24))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
