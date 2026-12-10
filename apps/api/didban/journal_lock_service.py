"""Date-range and sequence-range journal finalization locks ('دائم کردن اسناد')."""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_capabilities import capabilities
from .accounting_models import Draft
from .errors import require
from .period_lock_models import JournalRangeLock
from .period_lock_service import require_open_period
from .posting_models import JournalCorrectionDraft, NativeJournal
from .services import check_version, get_entity
from .workflow import audit, serialize_fact


def _active_locks(db: Session, company: str, kind: str | None = None) -> list[JournalRangeLock]:
    stmt = select(JournalRangeLock).where(
        JournalRangeLock.company_id == company,
        JournalRangeLock.active.is_(True),
    )
    if kind:
        stmt = stmt.where(JournalRangeLock.kind == kind)
    return list(db.scalars(stmt))


def require_unlocked_date(db: Session, company: str, target_date: date) -> None:
    """Block creating, editing, discarding, or posting any journal/draft inside a finalized date range."""
    hit = db.scalar(
        select(JournalRangeLock.id)
        .where(
            JournalRangeLock.company_id == company,
            JournalRangeLock.active.is_(True),
            JournalRangeLock.kind == "date_range",
            JournalRangeLock.from_date <= target_date,
            JournalRangeLock.to_date >= target_date,
        )
        .limit(1)
    )
    require(
        hit is None,
        "journal_date_locked",
        "این تاریخ در بازهٔ اسناد دائم‌شده قرار دارد و امکان ثبت، ویرایش یا حذف سند وجود ندارد.",
        409,
    )


def require_unlocked_sequence(db: Session, company: str, sequence: int) -> None:
    """Block modifying or inserting into a finalized journal number range."""
    hit = db.scalar(
        select(JournalRangeLock.id)
        .where(
            JournalRangeLock.company_id == company,
            JournalRangeLock.active.is_(True),
            JournalRangeLock.kind == "sequence_range",
            JournalRangeLock.from_sequence <= sequence,
            JournalRangeLock.to_sequence >= sequence,
        )
        .limit(1)
    )
    require(
        hit is None,
        "journal_sequence_locked",
        "این شماره سند در بازهٔ اسناد دائم‌شده قرار دارد و امکان تغییر یا صدور سند وجود ندارد.",
        409,
    )


def require_unlocked_journal(db: Session, company: str, journal: NativeJournal) -> None:
    """Ensure a posted journal is not covered by any active date or sequence finalization lock."""
    require_unlocked_date(db, company, journal.date)
    require_unlocked_sequence(db, company, journal.sequence)


def is_journal_locked(locks: list[JournalRangeLock], journal_date: date, sequence: int) -> bool:
    for lock in locks:
        if lock.kind == "date_range" and lock.from_date and lock.to_date:
            if lock.from_date <= journal_date <= lock.to_date:
                return True
        elif lock.kind == "sequence_range" and lock.from_sequence is not None and lock.to_sequence is not None:
            if lock.from_sequence <= sequence <= lock.to_sequence:
                return True
    return False


def list_range_locks(db: Session, company: str, period_id: str, user: m.User) -> dict[str, Any]:
    get_entity(db, m.Period, company, period_id)
    caps = capabilities(db, company, user)
    items = list(
        db.scalars(
            select(JournalRangeLock)
            .where(JournalRangeLock.company_id == company, JournalRangeLock.period_id == period_id)
            .order_by(JournalRangeLock.created_at.desc(), JournalRangeLock.id.desc())
        )
    )
    max_seq = (
        db.scalar(select(func.max(NativeJournal.sequence)).where(NativeJournal.company_id == company)) or 0
    )
    min_period_seq = db.scalar(
        select(func.min(NativeJournal.sequence)).where(
            NativeJournal.company_id == company, NativeJournal.period_id == period_id
        )
    )
    max_period_seq = db.scalar(
        select(func.max(NativeJournal.sequence)).where(
            NativeJournal.company_id == company, NativeJournal.period_id == period_id
        )
    )
    return {
        "period_id": period_id,
        "items": [serialize_fact(item) for item in items],
        "max_sequence": max_seq,
        "period_min_sequence": min_period_seq,
        "period_max_sequence": max_period_seq,
        "can_lock": caps["can_post"],
        "can_unlock": caps["can_reopen"],
    }


def create_range_lock(
    db: Session, company: str, user: m.User, period_id: str, data: dict[str, Any]
) -> dict[str, Any]:
    caps = capabilities(db, company, user)
    require(caps["can_post"], "permission_denied", "اجازهٔ دائم کردن اسناد را ندارید.", 403)
    period = get_entity(db, m.Period, company, period_id)
    require_open_period(db, company, period.id)
    reason = str(data.get("reason") or "").strip()
    require(bool(reason), "reason_required", "دلیل دائم کردن اسناد را بنویسید.")
    kind = data["kind"]

    if kind == "date_range":
        from_date = data.get("from_date")
        to_date = data.get("to_date")
        require(from_date is not None and to_date is not None, "invalid_date_range", "تاریخ شروع و پایان را وارد کنید.")
        require(from_date <= to_date, "invalid_date_range", "تاریخ شروع نباید از تاریخ پایان بزرگ‌تر باشد.")
        require(
            period.start <= from_date and to_date <= period.end,
            "date_outside_period",
            "بازهٔ تاریخی باید درون محدودهٔ دورهٔ مالی باشد.",
        )
        unposted_drafts = (
            db.scalar(
                select(func.count())
                .select_from(Draft)
                .where(
                    Draft.company_id == company,
                    Draft.state == "draft",
                    Draft.date >= from_date,
                    Draft.date <= to_date,
                )
            )
            or 0
        )
        require(
            unposted_drafts == 0,
            "unposted_drafts_in_range",
            "در این بازهٔ تاریخی پیش‌نویس ثبت‌نشده وجود دارد؛ ابتدا آن‌ها را ثبت یا کنار بگذارید.",
            409,
        )
        lock = JournalRangeLock(
            company_id=company,
            period_id=period.id,
            kind="date_range",
            from_date=from_date,
            to_date=to_date,
            active=True,
            actor_id=user.id,
            reason=reason,
        )
    else:
        from_seq = data.get("from_sequence")
        to_seq = data.get("to_sequence")
        require(
            from_seq is not None and to_seq is not None,
            "invalid_sequence_range",
            "شماره سند شروع و پایان را وارد کنید.",
        )
        require(from_seq <= to_seq, "invalid_sequence_range", "شماره شروع نباید از شماره پایان بزرگ‌تر باشد.")
        max_seq = (
            db.scalar(select(func.max(NativeJournal.sequence)).where(NativeJournal.company_id == company)) or 0
        )
        require(
            to_seq <= max_seq,
            "sequence_range_exceeds_posted",
            "شمارهٔ پایانی از آخرین سند قطعی ثبت‌شده بیشتر است.",
            409,
        )
        in_range_count = (
            db.scalar(
                select(func.count())
                .select_from(NativeJournal)
                .where(
                    NativeJournal.company_id == company,
                    NativeJournal.period_id == period.id,
                    NativeJournal.sequence >= from_seq,
                    NativeJournal.sequence <= to_seq,
                )
            )
            or 0
        )
        require(
            in_range_count > 0,
            "no_journals_in_range",
            "در این بازهٔ شماره سند، سند قطعی در این دوره وجود ندارد.",
            409,
        )
        pending_correction = db.scalar(
            select(JournalCorrectionDraft.id)
            .join(
                NativeJournal,
                (JournalCorrectionDraft.company_id == NativeJournal.company_id)
                & (JournalCorrectionDraft.original_journal_id == NativeJournal.id),
            )
            .join(
                Draft,
                (JournalCorrectionDraft.company_id == Draft.company_id)
                & (JournalCorrectionDraft.draft_id == Draft.id),
            )
            .where(
                JournalCorrectionDraft.company_id == company,
                Draft.state == "draft",
                NativeJournal.sequence >= from_seq,
                NativeJournal.sequence <= to_seq,
            )
            .limit(1)
        )
        require(
            pending_correction is None,
            "unposted_drafts_in_range",
            "برای یکی از اسناد این بازه پیش‌نویس اصلاح یا برگشت ثبت‌نشده وجود دارد؛ ابتدا آن را تعیین تکلیف کنید.",
            409,
        )
        lock = JournalRangeLock(
            company_id=company,
            period_id=period.id,
            kind="sequence_range",
            from_sequence=from_seq,
            to_sequence=to_seq,
            active=True,
            actor_id=user.id,
            reason=reason,
        )

    db.add(lock)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "period.journal_range_locked",
        lock.id,
        {
            "period_id": period.id,
            "kind": lock.kind,
            "from_date": lock.from_date.isoformat() if lock.from_date else None,
            "to_date": lock.to_date.isoformat() if lock.to_date else None,
            "from_sequence": lock.from_sequence,
            "to_sequence": lock.to_sequence,
            "reason": reason,
        },
    )
    return serialize_fact(lock)


def unlock_range_lock(
    db: Session,
    company: str,
    user: m.User,
    period_id: str,
    lock_id: str,
    reason: str,
    expected_version: int,
) -> dict[str, Any]:
    caps = capabilities(db, company, user)
    require(caps["can_reopen"], "permission_denied", "اجازهٔ بازگشایی قفل اسناد دائم‌شده را ندارید.", 403)
    get_entity(db, m.Period, company, period_id)
    lock = get_entity(db, JournalRangeLock, company, lock_id)
    require(lock.period_id == period_id, "not_found", "قفل مورد نظر در این دوره یافت نشد.", 404)
    check_version(lock, expected_version)
    require(lock.active, "journal_range_already_unlocked", "این قفل قبلاً بازگشایی شده است.", 409)
    clean_reason = reason.strip()
    require(bool(clean_reason), "reason_required", "دلیل بازگشایی قفل را بنویسید.")

    lock.active = False
    lock.unlock_reason = clean_reason
    lock.unlocked_by = user.id
    lock.unlocked_at = datetime.now(UTC)
    lock.version += 1
    db.flush()
    audit(
        db,
        company,
        user.id,
        "period.journal_range_unlocked",
        lock.id,
        {
            "period_id": period_id,
            "kind": lock.kind,
            "reason": clean_reason,
            "version": lock.version,
        },
    )
    return serialize_fact(lock)
