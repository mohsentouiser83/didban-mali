"""Installation-configured daily limits on model attempts, tracked per company."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import PermissionDeniedError
from didban.integrations.models import ProviderRequestEvent
from didban.settings import get_settings

LIMIT_REASON = "model_daily_attempt_limit"


@dataclass(frozen=True)
class DailyUsage:
    utc_day: date
    reserved_attempts: int
    limit: int | None
    remaining_attempts: int | None


def _count(session: Session, company_id: uuid.UUID, day: date) -> int:
    start = datetime.combine(day, time.min, tzinfo=UTC)
    if day == date.max:
        return 0
    field = ProviderRequestEvent.inference_attempt_at
    return (
        session.scalar(
            select(func.count())
            .select_from(ProviderRequestEvent)
            .where(
                ProviderRequestEvent.company_id == company_id,
                field >= start,
                field < start + timedelta(days=1),
            )
        )
        or 0
    )


def attempt_time(session: Session, company_id: uuid.UUID) -> datetime | None:
    """Reserve capacity as part of the same transaction that writes the attempt event."""
    limit = get_settings().ai_daily_inference_attempt_limit
    if limit is None:
        return datetime.now(UTC)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.model-usage:{company_id}"},
    )
    now = datetime.now(UTC)
    return now if _count(session, company_id, now.date()) < limit else None


def daily(session: Session, access: CompanyAccess, utc_day: date | None) -> DailyUsage:
    access.require("company_settings", "view")
    if not access.actor.is_installation_admin:
        raise PermissionDeniedError("model usage requires installation administration")
    if access.branch_scope != "all":
        raise PermissionDeniedError("company-wide model usage requires access to all branches")
    day = utc_day or datetime.now(UTC).date()
    attempts = _count(session, access.company_id, day)
    limit = get_settings().ai_daily_inference_attempt_limit
    return DailyUsage(day, attempts, limit, max(limit - attempts, 0) if limit is not None else None)
