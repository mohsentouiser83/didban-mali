"""Independent, append-only date and journal sequence locks within a fiscal year."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import periods
from didban.persistence.models import FiscalPeriod, JournalRangeLock, JournalRangeReopen
from didban.trade.orders import lock_current_membership


@dataclass(frozen=True)
class RangeRecord:
    lock: JournalRangeLock
    reopen: JournalRangeReopen | None


def _rows(access: CompanyAccess):
    return (
        select(JournalRangeLock, JournalRangeReopen)
        .outerjoin(
            JournalRangeReopen,
            and_(
                JournalRangeReopen.company_id == JournalRangeLock.company_id,
                JournalRangeReopen.lock_id == JournalRangeLock.id,
            ),
        )
        .where(JournalRangeLock.company_id == access.company_id)
    )


def list_ranges(session: Session, access: CompanyAccess) -> list[RangeRecord]:
    access.require("journal_range_locks", "view")
    return [
        RangeRecord(lock, reopen)
        for lock, reopen in session.execute(
            _rows(access).order_by(JournalRangeLock.created_at.desc(), JournalRangeLock.id.desc())
        )
    ]


def _year(session: Session, access: CompanyAccess, year: int) -> FiscalPeriod:
    period = session.get(
        FiscalPeriod, (access.company_id, year), with_for_update=True, populate_existing=True
    )
    if period is None:
        raise NotFoundError("fiscal period not found")
    return period


def create(
    session: Session,
    access: CompanyAccess,
    *,
    year: int,
    reason: str,
    start_date: date | None,
    end_date: date | None,
    start_sequence: int | None,
    end_sequence: int | None,
) -> RangeRecord:
    access = lock_current_membership(session, access)
    periods._require_lock_authority(access)
    period = _year(session, access, year)
    if (start_date is None) != (end_date is None) or (
        start_date is not None
        and not period.start_date <= start_date <= end_date <= period.end_date
    ):
        raise InvalidInputError("invalid journal date lock range", field_name="start_date")
    if (start_sequence is None) != (end_sequence is None) or (
        start_sequence is not None and not 0 < start_sequence <= end_sequence
    ):
        raise InvalidInputError("invalid journal number lock range", field_name="start_sequence")
    if start_date is None and start_sequence is None:
        raise InvalidInputError("select a journal lock range", field_name="start_date")
    lock = JournalRangeLock(
        company_id=access.company_id,
        id=uuid.uuid4(),
        fiscal_year=year,
        start_date=start_date,
        end_date=end_date,
        start_sequence=start_sequence,
        end_sequence=end_sequence,
        reason=periods._lock_reason(reason),
        actor_id=access.actor.user_id,
    )
    session.add(lock)
    session.flush()
    return RangeRecord(lock, None)


def reopen(session: Session, access: CompanyAccess, lock_id: uuid.UUID, reason: str) -> RangeRecord:
    access = lock_current_membership(session, access)
    periods._require_lock_authority(access)
    lock = session.get(JournalRangeLock, (access.company_id, lock_id))
    if lock is None:
        raise NotFoundError("journal range lock not found")
    _year(session, access, lock.fiscal_year)
    if session.get(JournalRangeReopen, (access.company_id, lock.id)) is not None:
        raise ConflictError("journal range is already reopened")
    event = JournalRangeReopen(
        company_id=access.company_id,
        lock_id=lock.id,
        actor_id=access.actor.user_id,
        reason=periods._lock_reason(reason),
    )
    session.add(event)
    session.flush()
    return RangeRecord(lock, event)


def ensure_unlocked(
    session: Session, access: CompanyAccess, *, year: int, day: date, sequence: int
):
    query = (
        _rows(access)
        .where(
            JournalRangeLock.fiscal_year == year,
            JournalRangeReopen.lock_id.is_(None),
            or_(
                and_(JournalRangeLock.start_date <= day, JournalRangeLock.end_date >= day),
                and_(
                    JournalRangeLock.start_sequence <= sequence,
                    JournalRangeLock.end_sequence >= sequence,
                ),
            ),
        )
        .limit(1)
    )
    if session.execute(query).first() is not None:
        raise ConflictError("journal date or number is locked", field_name="document_date")
