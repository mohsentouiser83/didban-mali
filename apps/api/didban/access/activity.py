"""Append-only operational activity. The log stores request metadata only."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import String, case, cast, func, insert, or_, select, text, tuple_
from sqlalchemy.orm import Session

from didban.access.service import Actor
from didban.errors import PermissionDeniedError
from didban.persistence.models import Company, SystemActivity, User

TEHRAN = ZoneInfo("Asia/Tehran")
CHANNEL_LABELS = {
    "application": "برنامه",
    "telegram": "تلگرام",
    "bale": "بله",
    "system": "سامانه",
}
ANONYMOUS = "شناسایی‌نشده"


@dataclass(frozen=True)
class ActivityFilters:
    actor_email: str | None = None
    company_name: str | None = None
    operation: str | None = None
    channel: str | None = None
    method: str | None = None
    status_code: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    search: str | None = None


def record(
    session: Session,
    *,
    actor_id: uuid.UUID | None,
    company_id: uuid.UUID | None,
    channel: str,
    operation: str,
    method: str,
    status_code: int,
) -> None:
    session.execute(
        insert(SystemActivity).values(
            id=uuid.uuid4(),
            actor_user_id=actor_id,
            company_id=select(Company.id).where(Company.id == company_id).scalar_subquery(),
            channel=channel,
            operation=operation,
            method=method,
            status_code=status_code,
            created_at=datetime.now(UTC),
        )
    )


@dataclass(frozen=True)
class Entry:
    id: uuid.UUID
    actor_email: str | None
    company_name: str | None
    channel: str
    operation: str
    method: str | None
    status_code: int | None
    created_at: datetime


@contextmanager
def entries(
    session: Session,
    actor: Actor,
    filters: ActivityFilters,
    *,
    limit: int | None = None,
    before: tuple[datetime, uuid.UUID] | None = None,
) -> Iterator[Iterator[Entry]]:
    if not actor.is_installation_admin:
        raise PermissionDeniedError("installation administrator required")
    session.execute(
        text("SELECT set_config('didban.activity_viewer', :viewer, true)"),
        {"viewer": str(actor.user_id)},
    )
    actor_email = func.coalesce(
        User.email, case((SystemActivity.channel == "system", "سامانه"), else_=ANONYMOUS)
    )
    company_name = func.coalesce(Company.name, "نصب")
    query = (
        select(
            SystemActivity.id,
            User.email,
            Company.name,
            SystemActivity.channel,
            SystemActivity.operation,
            SystemActivity.method,
            SystemActivity.status_code,
            SystemActivity.created_at,
        )
        .outerjoin(User, User.id == SystemActivity.actor_user_id)
        .outerjoin(Company, Company.id == SystemActivity.company_id)
        .order_by(SystemActivity.created_at.desc(), SystemActivity.id.desc())
    )
    for column, value in (
        (actor_email, filters.actor_email),
        (company_name, filters.company_name),
        (SystemActivity.operation, filters.operation),
    ):
        if value:
            query = query.where(column.icontains(value, autoescape=True))
    for column, value in (
        (SystemActivity.channel, filters.channel),
        (SystemActivity.method, filters.method),
        (SystemActivity.status_code, filters.status_code),
    ):
        if value is not None:
            query = query.where(column == value)
    if filters.search:
        search = filters.search
        query = query.where(
            or_(
                *(
                    column.icontains(search, autoescape=True)
                    for column in (
                        actor_email,
                        company_name,
                        SystemActivity.operation,
                        SystemActivity.method,
                    )
                ),
                SystemActivity.channel.in_(
                    [
                        key
                        for key, label in CHANNEL_LABELS.items()
                        if search in label or search in key
                    ]
                ),
                cast(SystemActivity.status_code, String).contains(
                    search, autoescape=True
                ),
            )
        )
    if filters.start_date:
        query = query.where(
            SystemActivity.created_at >= datetime.combine(filters.start_date, time.min, TEHRAN)
        )
    if filters.end_date:
        end = datetime.combine(filters.end_date, time.max, TEHRAN)
        query = query.where(SystemActivity.created_at <= end)
    if before:
        query = query.where(tuple_(SystemActivity.created_at, SystemActivity.id) < before)
    if limit is not None:
        query = query.limit(limit)
    else:
        query = query.execution_options(yield_per=1000)
    with session.execute(query) as result:
        yield (Entry(*row) for row in result)
