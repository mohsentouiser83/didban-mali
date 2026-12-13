"""ORM registry. Every mapped table is imported here."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _uuid(*, primary_key: bool = False) -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), primary_key=primary_key)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class OutboxMessage(Base):
    """Durable external or background work with a stable request identity."""

    __tablename__ = "outbox_messages"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID | None] = _uuid()
    topic: Mapped[str] = mapped_column(String(120))
    request_key: Mapped[str] = mapped_column(String(200))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))
    attempts: Mapped[int] = mapped_column(Integer)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Organization(Base):
    """The single organization of a private installation."""

    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    display_name: Mapped[str] = mapped_column(String(120))
    passphrase_hash: Mapped[str] = mapped_column(Text)
    is_installation_admin: Mapped[bool] = mapped_column(Boolean)
    is_active: Mapped[bool] = mapped_column(Boolean)
    failed_attempts: Mapped[int] = mapped_column(Integer)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    user_id: Mapped[uuid.UUID] = _uuid()
    token_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    organization_id: Mapped[uuid.UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(200))
    profile: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    created_by: Mapped[uuid.UUID] = _uuid()
    created_at: Mapped[datetime] = _created()


class Branch(Base):
    __tablename__ = "branches"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "memberships"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID] = _uuid()
    user_id: Mapped[uuid.UUID] = _uuid()
    role: Mapped[str] = mapped_column(String(20))
    branch_scope: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean)
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class MembershipBranch(Base):
    __tablename__ = "membership_branches"

    company_id: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    branch_id: Mapped[uuid.UUID] = _uuid(primary_key=True)


class PermissionOverride(Base):
    __tablename__ = "permission_overrides"

    company_id: Mapped[uuid.UUID] = _uuid()
    membership_id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    module: Mapped[str] = mapped_column(String(40), primary_key=True)
    action: Mapped[str] = mapped_column(String(20), primary_key=True)
    effect: Mapped[str] = mapped_column(String(5))
    granted_by: Mapped[uuid.UUID] = _uuid()
    granted_at: Mapped[datetime] = _created()


class AccessAuditEvent(Base):
    __tablename__ = "access_audit_events"

    id: Mapped[uuid.UUID] = _uuid(primary_key=True)
    company_id: Mapped[uuid.UUID | None] = _uuid()
    actor_user_id: Mapped[uuid.UUID | None] = _uuid()
    subject_user_id: Mapped[uuid.UUID | None] = _uuid()
    event: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()


REGISTRY: tuple[type[Base], ...] = (
    OutboxMessage,
    Organization,
    User,
    AuthSession,
    Company,
    Branch,
    Membership,
    MembershipBranch,
    PermissionOverride,
    AccessAuditEvent,
)
