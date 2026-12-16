"""Fiscal-year periods, their months, and their independent, audited posting locks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import service as company_settings
from didban.company.fiscal import fiscal_months, fiscal_year, fiscal_year_of
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.persistence.models import (
    FiscalMonth,
    FiscalMonthEvent,
    FiscalPeriod,
    FiscalPeriodEvent,
    User,
)

PeriodAction = Literal["created", "closed", "reopened"]
MAX_REASON_LENGTH = 500


@dataclass(frozen=True)
class PeriodEvent:
    action: str
    version: int
    reason: str | None
    actor_name: str | None
    created_at: datetime


def list_periods(
    session: Session, access: CompanyAccess, *, today: date
) -> tuple[int, list[FiscalPeriod]]:
    periods = period_rows(session, access)
    settings = company_settings.ensure_settings(session, access)
    year = fiscal_year_of(today, settings.fiscal_year_start_month)
    return year.name, periods


def period_rows(
    session: Session, access: CompanyAccess, *, permission: Literal["view", "export"] = "view"
) -> list[FiscalPeriod]:
    access.require("periods", permission)
    return list(
        session.scalars(
            select(FiscalPeriod)
            .where(FiscalPeriod.company_id == access.company_id)
            .order_by(FiscalPeriod.fiscal_year.desc())
        )
    )


def _record_change(
    session: Session,
    access: CompanyAccess,
    period: FiscalPeriod,
    action: PeriodAction,
    reason: str | None = None,
) -> None:
    session.flush()
    session.add(
        FiscalPeriodEvent(
            company_id=access.company_id,
            fiscal_year=period.fiscal_year,
            version=period.version,
            action=action,
            reason=reason,
            actor_id=access.actor.user_id,
        )
    )
    session.flush()
    session.refresh(period)


def _record_month_change(
    session: Session,
    access: CompanyAccess,
    month: FiscalMonth,
    action: PeriodAction,
    reason: str | None = None,
) -> None:
    session.flush()
    session.add(
        FiscalMonthEvent(
            company_id=access.company_id,
            fiscal_year=month.fiscal_year,
            month=month.month,
            version=month.version,
            action=action,
            reason=reason,
            actor_id=access.actor.user_id,
        )
    )
    session.flush()
    session.refresh(month)


def _lock_reason(reason: str) -> str:
    reason = reason.strip()
    if not reason or len(reason) > MAX_REASON_LENGTH:
        raise InvalidInputError("fiscal period change requires a reason", field_name="reason")
    return reason


def _require_lock_authority(access: CompanyAccess) -> None:
    access.require("periods", "approve")
    if access.branch_scope != "all":
        raise PermissionDeniedError("period locking requires all-branch scope")


def create_period(session: Session, access: CompanyAccess, *, year: int) -> FiscalPeriod:
    access.require("periods", "create")
    # Keep the calendar read, first-period lock, period and audit in one transaction.
    # Locking the settings row also serializes two period creations for a company.
    settings = company_settings.lock_fiscal_calendar(session, access)
    try:
        bounds = fiscal_year(year, settings.fiscal_year_start_month)
    except ValueError as exc:
        raise InvalidInputError("unsupported fiscal year", field_name="fiscal_year") from exc
    if session.get(FiscalPeriod, (access.company_id, year)) is not None:
        raise ConflictError("fiscal period already exists", field_name="fiscal_year")
    period = FiscalPeriod(
        company_id=access.company_id,
        fiscal_year=year,
        start_date=bounds.start,
        end_date=bounds.end,
        is_closed=False,
        version=1,
    )
    session.add(period)
    _record_change(session, access, period, "created")
    # D30: the year's twelve months are created with it from the same calendar.
    for bounds in fiscal_months(year, settings.fiscal_year_start_month):
        month = FiscalMonth(
            company_id=access.company_id,
            fiscal_year=year,
            month=bounds.number,
            start_date=bounds.start,
            end_date=bounds.end,
            is_closed=False,
            version=1,
        )
        session.add(month)
        _record_month_change(session, access, month, "created")
    return period


def change_lock(
    session: Session,
    access: CompanyAccess,
    *,
    year: int,
    version: int,
    is_closed: bool,
    reason: str,
) -> FiscalPeriod:
    _require_lock_authority(access)
    reason = _lock_reason(reason)
    period = session.get(
        FiscalPeriod, (access.company_id, year), with_for_update=True, populate_existing=True
    )
    if period is None:
        raise NotFoundError("fiscal period not found")
    if period.version != version:
        raise ConflictError("fiscal period version changed")
    if period.is_closed == is_closed:
        raise ConflictError("fiscal period already has this status")
    # The year row lock is taken first, so a concurrent month reopen either
    # committed already and is counted here, or waits and then sees a closed year.
    if is_closed and session.scalar(
        select(func.count())
        .select_from(FiscalMonth)
        .where(
            FiscalMonth.company_id == access.company_id,
            FiscalMonth.fiscal_year == year,
            FiscalMonth.is_closed.is_(False),
        )
    ):
        raise ConflictError("close every month before closing the fiscal year")
    period.is_closed = is_closed
    period.version += 1
    period.updated_at = func.now()  # type: ignore[assignment]
    _record_change(session, access, period, "closed" if is_closed else "reopened", reason)
    return period


def month_rows(
    session: Session,
    access: CompanyAccess,
    *,
    year: int,
    permission: Literal["view", "export"] = "view",
) -> list[FiscalMonth]:
    access.require("periods", permission)
    if session.get(FiscalPeriod, (access.company_id, year)) is None:
        raise NotFoundError("fiscal period not found")
    return list(
        session.scalars(
            select(FiscalMonth)
            .where(FiscalMonth.company_id == access.company_id, FiscalMonth.fiscal_year == year)
            .order_by(FiscalMonth.month)
        )
    )


def change_month_lock(
    session: Session,
    access: CompanyAccess,
    *,
    year: int,
    month: int,
    version: int,
    is_closed: bool,
    reason: str,
) -> FiscalMonth:
    """Close or reopen one month with the annual lock's authority and audit (D30)."""
    _require_lock_authority(access)
    reason = _lock_reason(reason)
    # Lock order is year then month, as in posting and the annual lock.
    period = session.get(
        FiscalPeriod,
        (access.company_id, year),
        with_for_update={"read": True},
        populate_existing=True,
    )
    if period is None:
        raise NotFoundError("fiscal period not found")
    row = session.get(
        FiscalMonth,
        (access.company_id, year, month),
        with_for_update=True,
        populate_existing=True,
    )
    if row is None:
        raise NotFoundError("fiscal month not found")
    if row.version != version:
        raise ConflictError("fiscal month version changed")
    if row.is_closed == is_closed:
        raise ConflictError("fiscal month already has this status")
    if not is_closed and period.is_closed:
        raise ConflictError("reopen the fiscal year before reopening its month")
    row.is_closed = is_closed
    row.version += 1
    row.updated_at = func.now()  # type: ignore[assignment]
    _record_month_change(session, access, row, "closed" if is_closed else "reopened", reason)
    return row


def require_open_for_commit(
    session: Session, access: CompanyAccess, *, year: int, document_date: date,
    exclusive_year: bool = False,
) -> tuple[FiscalPeriod, FiscalMonth]:
    """Keep the fiscal year and its month open until the caller's transaction ends."""
    period = session.get(
        FiscalPeriod,
        (access.company_id, year),
        with_for_update={"read": not exclusive_year},
        populate_existing=True,
    )
    if period is None or not period.start_date <= document_date <= period.end_date:
        raise ConflictError("journal date is outside its fiscal period", field_name="document_date")
    if period.is_closed:
        raise ConflictError("fiscal period is closed", field_name="document_date")
    month = session.scalars(
        select(FiscalMonth)
        .where(
            FiscalMonth.company_id == access.company_id,
            FiscalMonth.fiscal_year == year,
            FiscalMonth.start_date <= document_date,
            FiscalMonth.end_date >= document_date,
        )
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if month is None:
        raise ConflictError("journal date has no fiscal month", field_name="document_date")
    if month.is_closed:
        raise ConflictError("fiscal month is closed", field_name="document_date")
    return period, month


def history(
    session: Session, access: CompanyAccess, *, year: int,
    permission: Literal["view", "export"] = "view",
) -> list[PeriodEvent]:
    access.require("periods", permission)
    if session.get(FiscalPeriod, (access.company_id, year)) is None:
        raise NotFoundError("fiscal period not found")
    rows = session.execute(
        select(FiscalPeriodEvent, User.display_name)
        .join(User, FiscalPeriodEvent.actor_id == User.id)
        .where(
            FiscalPeriodEvent.company_id == access.company_id,
            FiscalPeriodEvent.fiscal_year == year,
        )
        .order_by(FiscalPeriodEvent.version.desc())
    )
    return [
        PeriodEvent(
            action=event.action,
            version=event.version,
            reason=event.reason,
            actor_name=actor_name,
            created_at=event.created_at,
        )
        for event, actor_name in rows
    ]


def month_history(
    session: Session,
    access: CompanyAccess,
    *,
    year: int,
    month: int,
    permission: Literal["view", "export"] = "view",
) -> list[PeriodEvent]:
    access.require("periods", permission)
    if session.get(FiscalMonth, (access.company_id, year, month)) is None:
        raise NotFoundError("fiscal month not found")
    rows = session.execute(
        select(FiscalMonthEvent, User.display_name)
        .join(User, FiscalMonthEvent.actor_id == User.id)
        .where(
            FiscalMonthEvent.company_id == access.company_id,
            FiscalMonthEvent.fiscal_year == year,
            FiscalMonthEvent.month == month,
        )
        .order_by(FiscalMonthEvent.version.desc())
    )
    return [
        PeriodEvent(
            action=event.action,
            version=event.version,
            reason=event.reason,
            actor_name=actor_name,
            created_at=event.created_at,
        )
        for event, actor_name in rows
    ]
