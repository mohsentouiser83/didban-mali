"""Treasury chequebook management extracted from treasury_service."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .accounting_service import capabilities
from .errors import DomainError
from .services import check_version, get_entity, membership, require
from .treasury_models import TreasuryAccount, TreasuryChequebook
from .workflow import audit, serialize_fact

_DIGIT_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CHEQUE_NUM_RE = re.compile(r"^[0-9]{1,30}$")


def _normalize_cheque_number(raw: str, field_label: str) -> str:
    cleaned = str(raw).strip().translate(_DIGIT_TRANSLATION)
    require(
        bool(_CHEQUE_NUM_RE.fullmatch(cleaned)),
        "invalid_chequebook_number",
        f"{field_label} باید عددی و حداکثر ۳۰ رقم باشد.",
    )
    return cleaned


def _validate_chequebook_range(
    db: Session,
    company: str,
    treasury_account_id: str,
    series: str | None,
    start_raw: str,
    end_raw: str,
    *,
    exclude_id: str | None = None,
) -> tuple[str, str]:
    start_str = _normalize_cheque_number(start_raw, "شماره شروع دسته‌چک")
    end_str = _normalize_cheque_number(end_raw, "شماره پایان دسته‌چک")
    start_int = int(start_str)
    end_int = int(end_str)
    require(
        end_int >= start_int,
        "chequebook_range_invalid",
        "شماره پایان دسته‌چک نمی‌تواند از شماره شروع کوچک‌تر باشد.",
    )
    require(
        end_int - start_int + 1 <= 1000,
        "chequebook_leaf_limit",
        "تعداد برگ‌های دسته‌چک در یک بازه نمی‌تواند بیش از ۱۰۰۰ برگ باشد.",
    )
    norm_series = series.strip() if series else None
    existing = db.scalars(
        select(TreasuryChequebook).where(
            TreasuryChequebook.company_id == company,
            TreasuryChequebook.treasury_account_id == treasury_account_id,
            TreasuryChequebook.active.is_(True),
        )
    )
    for book in existing:
        if exclude_id and book.id == exclude_id:
            continue
        if (book.series or None) != norm_series:
            continue
        other_start = int(book.start_number)
        other_end = int(book.end_number)
        if not (end_int < other_start or start_int > other_end):
            raise DomainError(
                "chequebook_range_overlap",
                f"بازه شماره چک با دسته‌چک «{book.title}» هم‌پوشانی دارد.",
                409,
            )
    return start_str, end_str


def _serialize_chequebook(db: Session, book: TreasuryChequebook) -> dict[str, Any]:
    bank = db.get(TreasuryAccount, book.treasury_account_id)
    data = serialize_fact(book)
    data["bank_account_name"] = bank.name if bank else None
    data["bank_name"] = bank.bank_name if bank else None
    data["leaf_count"] = int(book.end_number) - int(book.start_number) + 1
    return data


def list_chequebooks(
    db: Session,
    company: str,
    user: m.User,
    treasury_account_id: str | None = None,
    active_only: bool = False,
) -> dict[str, Any]:
    membership(db, company, user, "read")
    stmt = select(TreasuryChequebook).where(TreasuryChequebook.company_id == company)
    if treasury_account_id:
        stmt = stmt.where(TreasuryChequebook.treasury_account_id == treasury_account_id)
    if active_only:
        stmt = stmt.where(TreasuryChequebook.active.is_(True))
    books = list(db.scalars(stmt.order_by(TreasuryChequebook.created_at.desc())))
    return {"items": [_serialize_chequebook(db, b) for b in books]}


def create_chequebook(db: Session, company: str, user: m.User, data: dict[str, Any]) -> dict[str, Any]:
    require(
        capabilities(db, company, user)["can_manage_accounts"],
        "permission_denied",
        "اجازهٔ تعریف دسته‌چک ندارید.",
        403,
    )
    bank = get_entity(db, TreasuryAccount, company, data["treasury_account_id"])
    require(bank.kind == "bank", "chequebook_bank_required", "دسته‌چک فقط برای حساب بانکی تعریف می‌شود.")
    require(bank.active, "inactive_treasury_account", "حساب بانکی انتخاب‌شده غیرفعال است.", 409)
    series = data.get("series").strip() if data.get("series") else None
    start_str, end_str = _validate_chequebook_range(
        db,
        company,
        bank.id,
        series,
        data["start_number"],
        data["end_number"],
    )
    book = TreasuryChequebook(
        company_id=company,
        treasury_account_id=bank.id,
        title=str(data["title"]).strip(),
        series=series,
        start_number=start_str,
        end_number=end_str,
        active=bool(data.get("active", True)),
        notes=data.get("notes").strip() if data.get("notes") else None,
    )
    db.add(book)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "treasury.chequebook_created",
        book.id,
        {"treasury_account_id": bank.id, "start_number": start_str, "end_number": end_str},
    )
    return _serialize_chequebook(db, book)


def update_chequebook(
    db: Session,
    company: str,
    user: m.User,
    chequebook_id: str,
    data: dict[str, Any],
    expected_version: int,
) -> dict[str, Any]:
    require(
        capabilities(db, company, user)["can_manage_accounts"],
        "permission_denied",
        "اجازهٔ ویرایش دسته‌چک ندارید.",
        403,
    )
    book = get_entity(db, TreasuryChequebook, company, chequebook_id)
    check_version(book, expected_version)
    next_series = data["series"].strip() if "series" in data and data["series"] else (
        None if "series" in data else book.series
    )
    next_start = data.get("start_number", book.start_number)
    next_end = data.get("end_number", book.end_number)
    next_active = bool(data["active"]) if "active" in data else book.active
    if next_active:
        start_str, end_str = _validate_chequebook_range(
            db,
            company,
            book.treasury_account_id,
            next_series,
            next_start,
            next_end,
            exclude_id=book.id,
        )
    else:
        start_str = _normalize_cheque_number(next_start, "شماره شروع دسته‌چک")
        end_str = _normalize_cheque_number(next_end, "شماره پایان دسته‌چک")
        require(int(end_str) >= int(start_str), "chequebook_range_invalid", "شماره پایان دسته‌چک نمی‌تواند از شماره شروع کوچک‌تر باشد.")
    if "title" in data and data["title"] is not None:
        book.title = str(data["title"]).strip()
    if "series" in data:
        book.series = next_series
    book.start_number = start_str
    book.end_number = end_str
    book.active = next_active
    if "notes" in data:
        book.notes = data["notes"].strip() if data["notes"] else None
    book.version += 1
    db.flush()
    audit(
        db,
        company,
        user.id,
        "treasury.chequebook_updated",
        book.id,
        {"start_number": start_str, "end_number": end_str, "active": next_active},
    )
    return _serialize_chequebook(db, book)
