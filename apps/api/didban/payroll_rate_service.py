"""Service layer for versioned, effective-dated payroll rate sets, verification, and reminders."""

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import jdatetime
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .errors import require
from .money_type import canonical_money
from .payroll_models import PayrollRateSet
from .security import require_payroll_access, require_payroll_rate_management
from .services import check_version, get_entity
from .workflow import audit

RATE_DISCLAIMER_VERIFIED = "محاسبهٔ کمکی با نرخ تأییدشده توسط کاربر"
RATE_DISCLAIMER_UNVERIFIED = "محاسبهٔ کمکی با نرخ تأییدنشده (ثبت سند مسدود است)"


def _normalize_brackets(raw: Any) -> list[dict[str, str]]:
    if not raw:
        return []
    result: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, dict):
            lo = canonical_money(str(item["lower"]))
            hi = canonical_money(str(item["upper"]))
            rate = canonical_money(str(item["rate"]))
        else:
            lo_raw, hi_raw, rate_raw = item
            lo = canonical_money(str(lo_raw))
            hi = canonical_money(str(hi_raw))
            rate = canonical_money(str(rate_raw))
        require(Decimal(hi) > Decimal(lo), "invalid_tax_bracket", "سقف پلکان مالیاتی باید بیشتر از کف آن باشد.", 422)
        require(
            Decimal("0") <= Decimal(rate) <= Decimal("1"),
            "invalid_tax_rate",
            "نرخ پلکان مالیاتی باید بین ۰ تا ۱ باشد.",
            422,
        )
        result.append({"lower": lo, "upper": hi, "rate": rate})
    result.sort(key=lambda b: Decimal(b["lower"]))
    return result


def serialize_rate_set(rs: PayrollRateSet) -> dict[str, Any]:
    return {
        "id": rs.id,
        "company_id": rs.company_id,
        "jalali_year": rs.jalali_year,
        "effective_from": str(rs.effective_from),
        "daily_min_wage": rs.daily_min_wage,
        "monthly_grocery_allowance": rs.monthly_grocery_allowance,
        "monthly_housing_allowance": rs.monthly_housing_allowance,
        "monthly_marital_allowance": rs.monthly_marital_allowance,
        "monthly_child_allowance_per_child": rs.monthly_child_allowance_per_child,
        "daily_tenure_base": rs.daily_tenure_base,
        "insurance_ceiling_multiplier": rs.insurance_ceiling_multiplier,
        "insurance_ceiling": rs.insurance_ceiling,
        "employee_insurance_rate": rs.employee_insurance_rate,
        "employer_insurance_rate": rs.employer_insurance_rate,
        "unemployment_insurance_rate": rs.unemployment_insurance_rate,
        "standard_monthly_hours": rs.standard_monthly_hours,
        "overtime_multiplier": rs.overtime_multiplier,
        "tax_exempt_threshold_monthly": rs.tax_exempt_threshold_monthly,
        "tax_brackets_monthly": rs.tax_brackets_monthly or [],
        "source_reference": rs.source_reference,
        "status": rs.status,
        "verified_by": rs.verified_by,
        "verified_at": rs.verified_at.isoformat() if rs.verified_at else None,
        "created_by": rs.created_by,
        "notes": rs.notes,
        "version": rs.version,
    }


def rate_set_to_snapshot(rs: PayrollRateSet) -> dict[str, Any]:
    """Return an immutable JSON-serializable snapshot of a rate set for PayrollRun storage."""
    return serialize_rate_set(rs)


def select_rate_set_for_date(
    db: Session,
    company: str,
    target_date: date,
    *,
    jalali_year: int | None = None,
) -> PayrollRateSet | None:
    """Select the applicable rate set for `target_date` within the same Jalali year.

    Prefers `verified` rate sets with `effective_from <= target_date` ordered by
    `effective_from DESC, version DESC`. If none is verified, falls back to a `draft`
    rate set for that same year so the run is calculated as `unverified_period_rates`.
    Never falls back silently to a previous Jalali year.
    """
    resolved_year = jalali_year if jalali_year is not None else jdatetime.date.fromgregorian(date=target_date).year
    verified = db.scalar(
        select(PayrollRateSet)
        .where(
            PayrollRateSet.company_id == company,
            PayrollRateSet.jalali_year == resolved_year,
            PayrollRateSet.effective_from <= target_date,
            PayrollRateSet.status == "verified",
        )
        .order_by(PayrollRateSet.effective_from.desc(), PayrollRateSet.version.desc(), PayrollRateSet.created_at.desc())
        .limit(1)
    )
    if verified is not None:
        return verified

    return db.scalar(
        select(PayrollRateSet)
        .where(
            PayrollRateSet.company_id == company,
            PayrollRateSet.jalali_year == resolved_year,
            PayrollRateSet.effective_from <= target_date,
            PayrollRateSet.status == "draft",
        )
        .order_by(PayrollRateSet.effective_from.desc(), PayrollRateSet.version.desc(), PayrollRateSet.created_at.desc())
        .limit(1)
    )


def next_year_rate_reminder_status(
    db: Session,
    company: str,
    today_jalali: jdatetime.date | None = None,
) -> dict[str, Any]:
    """Check whether the Esfand 15 – Ordibehesht 31 reminder applies for missing verified rates."""
    today_j = today_jalali or jdatetime.date.today()
    in_window = (today_j.month == 12 and today_j.day >= 15) or today_j.month in (1, 2)
    target_year = today_j.year + 1 if today_j.month == 12 else today_j.year
    if not in_window:
        return {
            "in_window": False,
            "show_next_year_reminder": False,
            "target_jalali_year": target_year,
            "message": None,
        }
    verified_exists = (
        db.scalar(
            select(PayrollRateSet.id).where(
                PayrollRateSet.company_id == company,
                PayrollRateSet.jalali_year == target_year,
                PayrollRateSet.status == "verified",
            )
        )
        is not None
    )
    if verified_exists:
        return {
            "in_window": True,
            "show_next_year_reminder": False,
            "target_jalali_year": target_year,
            "message": None,
        }
    return {
        "in_window": True,
        "show_next_year_reminder": True,
        "target_jalali_year": target_year,
        "message": "نرخ‌های سال بعد هنوز وارد یا تأیید نشده",
    }


def list_rate_sets(
    db: Session,
    company: str,
    user: m.User,
    *,
    jalali_year: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    require_payroll_access(db, company, user, write=False)
    q = select(PayrollRateSet).where(PayrollRateSet.company_id == company)
    if jalali_year is not None:
        q = q.where(PayrollRateSet.jalali_year == jalali_year)
    if status:
        q = q.where(PayrollRateSet.status == status)
    q = q.order_by(PayrollRateSet.jalali_year.desc(), PayrollRateSet.effective_from.desc(), PayrollRateSet.version.desc())
    items = [serialize_rate_set(row) for row in db.scalars(q).all()]
    reminder = next_year_rate_reminder_status(db, company)
    return {
        "items": items,
        "reminder": reminder,
        "disclaimer": RATE_DISCLAIMER_VERIFIED,
    }


def _apply_rate_fields(rs: PayrollRateSet, data: dict[str, Any], *, partial: bool = False) -> None:
    money_fields = (
        "daily_min_wage",
        "monthly_grocery_allowance",
        "monthly_housing_allowance",
        "monthly_marital_allowance",
        "monthly_child_allowance_per_child",
        "daily_tenure_base",
        "insurance_ceiling_multiplier",
        "insurance_ceiling",
        "employee_insurance_rate",
        "employer_insurance_rate",
        "unemployment_insurance_rate",
        "standard_monthly_hours",
        "overtime_multiplier",
        "tax_exempt_threshold_monthly",
    )
    for field in money_fields:
        if field in data and data[field] is not None:
            val = canonical_money(data[field])
            require(Decimal(val) >= Decimal("0"), "invalid_rate_amount", "مقدار نرخ نمی‌تواند منفی باشد.", 422)
            setattr(rs, field, val)
        elif not partial and not getattr(rs, field, None):
            setattr(rs, field, "0")

    # Compute default insurance_ceiling if left 0 while daily_min_wage > 0
    if Decimal(rs.insurance_ceiling or "0") == Decimal("0") and Decimal(rs.daily_min_wage or "0") > Decimal("0"):
        rs.insurance_ceiling = canonical_money(
            Decimal(rs.daily_min_wage) * Decimal(rs.insurance_ceiling_multiplier or "7") * Decimal("30")
        )

    if "tax_brackets_monthly" in data and data["tax_brackets_monthly"] is not None:
        rs.tax_brackets_monthly = _normalize_brackets(data["tax_brackets_monthly"])
    if "source_reference" in data and data["source_reference"] is not None:
        rs.source_reference = str(data["source_reference"]).strip()
    if "notes" in data:
        rs.notes = str(data["notes"]).strip() if data["notes"] else None


def create_rate_set_draft(
    db: Session,
    company: str,
    user: m.User,
    data: dict[str, Any],
) -> dict[str, Any]:
    require_payroll_rate_management(db, company, user)
    rs = PayrollRateSet(
        company_id=company,
        jalali_year=int(data["jalali_year"]),
        effective_from=data["effective_from"],
        status="draft",
        created_by=user.id,
        version=1,
    )
    _apply_rate_fields(rs, data, partial=False)
    db.add(rs)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "payroll_rate_set.created",
        rs.id,
        {"jalali_year": rs.jalali_year, "effective_from": str(rs.effective_from), "status": rs.status},
    )
    return serialize_rate_set(rs)


def update_rate_set_draft(
    db: Session,
    company: str,
    user: m.User,
    rate_set_id: str,
    data: dict[str, Any],
    expected_version: int,
) -> dict[str, Any]:
    require_payroll_rate_management(db, company, user)
    rs = get_entity(db, PayrollRateSet, company, rate_set_id)
    check_version(rs, expected_version)
    require(
        rs.status == "draft",
        "rate_set_not_editable",
        "فقط پیش‌نویس نرخ حقوق قابل ویرایش است. برای تغییر نرخ تأییدشده، پیش‌نویس جدید بسازید.",
        409,
    )
    if "jalali_year" in data and data["jalali_year"] is not None:
        rs.jalali_year = int(data["jalali_year"])
    if "effective_from" in data and data["effective_from"] is not None:
        rs.effective_from = data["effective_from"]
    _apply_rate_fields(rs, data, partial=True)
    rs.version += 1
    db.flush()
    audit(
        db,
        company,
        user.id,
        "payroll_rate_set.updated",
        rs.id,
        {"jalali_year": rs.jalali_year, "effective_from": str(rs.effective_from), "version": rs.version},
    )
    return serialize_rate_set(rs)


def verify_rate_set(
    db: Session,
    company: str,
    user: m.User,
    rate_set_id: str,
    expected_version: int,
    *,
    source_reference: str | None = None,
) -> dict[str, Any]:
    require_payroll_rate_management(db, company, user)
    rs = get_entity(db, PayrollRateSet, company, rate_set_id)
    check_version(rs, expected_version)
    require(
        rs.status == "draft",
        "rate_set_not_verifiable",
        "فقط نسخهٔ پیش‌نویس قابل تأیید است.",
        409,
    )
    if source_reference is not None and source_reference.strip():
        rs.source_reference = source_reference.strip()
    require(
        bool(rs.source_reference and rs.source_reference.strip()),
        "source_reference_required",
        "برای تأیید نرخ، شماره مصوبه یا منبع رسمی را وارد کنید.",
        422,
    )
    require(
        Decimal(rs.daily_min_wage or "0") > Decimal("0"),
        "invalid_min_wage",
        "حداقل دستمزد روزانه باید بزرگ‌تر از صفر باشد.",
        422,
    )

    # Mark any previously verified rate set for the same (company_id, jalali_year, effective_from) as superseded
    previous_verified = db.scalars(
        select(PayrollRateSet).where(
            PayrollRateSet.company_id == company,
            PayrollRateSet.jalali_year == rs.jalali_year,
            PayrollRateSet.effective_from == rs.effective_from,
            PayrollRateSet.status == "verified",
            PayrollRateSet.id != rs.id,
        )
    ).all()
    for prev in previous_verified:
        prev.status = "superseded"
        prev.version += 1

    rs.status = "verified"
    rs.verified_by = user.id
    rs.verified_at = datetime.now(timezone.utc)
    rs.version += 1
    db.flush()
    audit(
        db,
        company,
        user.id,
        "payroll_rate_set.verified",
        rs.id,
        {
            "jalali_year": rs.jalali_year,
            "effective_from": str(rs.effective_from),
            "source_reference": rs.source_reference,
            "version": rs.version,
            "verified_by": user.id,
        },
    )
    return serialize_rate_set(rs)


def import_rate_set_draft(
    db: Session,
    company: str,
    user: m.User,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Import an external JSON rate payload strictly as `draft` (never `verified`)."""
    require_payroll_rate_management(db, company, user)
    rates = payload.get("rates") if isinstance(payload.get("rates"), dict) else payload
    jalali_year = int(payload.get("jalali_year") or rates.get("jalali_year"))
    eff_raw = payload.get("effective_from") or rates.get("effective_from")
    if isinstance(eff_raw, date):
        effective_from = eff_raw
    elif isinstance(eff_raw, str) and eff_raw.strip():
        effective_from = date.fromisoformat(eff_raw.strip())
    else:
        effective_from = jdatetime.date(jalali_year, 1, 1).togregorian()

    merged = dict(rates)
    merged["jalali_year"] = jalali_year
    merged["effective_from"] = effective_from
    merged["source_reference"] = str(
        payload.get("source_reference") or rates.get("source_reference") or "پیش‌نویس واردشده از فایل JSON بیرونی (نیازمند تأیید کاربر)"
    ).strip()
    # Explicitly strip any incoming status/verified flags so external sources are never trusted as verified.
    merged.pop("status", None)
    merged.pop("verified_by", None)
    merged.pop("verified_at", None)

    rs = PayrollRateSet(
        company_id=company,
        jalali_year=jalali_year,
        effective_from=effective_from,
        status="draft",
        created_by=user.id,
        version=1,
    )
    _apply_rate_fields(rs, merged, partial=False)
    db.add(rs)
    db.flush()
    audit(
        db,
        company,
        user.id,
        "payroll_rate_set.draft_imported",
        rs.id,
        {"jalali_year": rs.jalali_year, "effective_from": str(rs.effective_from), "source_reference": rs.source_reference},
    )
    return serialize_rate_set(rs)


def check_next_year_payroll_rates_and_notify(
    db: Session,
    company: str,
    *,
    today_jalali: jdatetime.date | None = None,
    external_json_path: str | None = None,
) -> dict[str, Any]:
    """Optional scheduled check (Esfand 15 – Ordibehesht): import draft JSON if provided and notify if unverified."""
    reminder = next_year_rate_reminder_status(db, company, today_jalali=today_jalali)
    if not reminder["in_window"] or not reminder["show_next_year_reminder"]:
        return {"notified": False, "imported_draft_id": None, **reminder}

    target_year = reminder["target_jalali_year"]
    imported_draft_id: str | None = None

    if external_json_path:
        path = Path(external_json_path)
        if path.is_file():
            has_any_for_year = (
                db.scalar(
                    select(PayrollRateSet.id).where(
                        PayrollRateSet.company_id == company,
                        PayrollRateSet.jalali_year == target_year,
                    )
                )
                is not None
            )
            if not has_any_for_year:
                raw = json.loads(path.read_text(encoding="utf-8"))
                items = raw.get("items") if isinstance(raw, dict) and isinstance(raw.get("items"), list) else [raw]
                for item in items:
                    if int(item.get("jalali_year") or 0) == target_year:
                        eff_raw = item.get("effective_from")
                        eff_date = (
                            date.fromisoformat(eff_raw)
                            if isinstance(eff_raw, str) and eff_raw.strip()
                            else jdatetime.date(target_year, 1, 1).togregorian()
                        )
                        rs = PayrollRateSet(
                            company_id=company,
                            jalali_year=target_year,
                            effective_from=eff_date,
                            status="draft",  # Never verified automatically
                            version=1,
                        )
                        _apply_rate_fields(
                            rs,
                            {
                                **(item.get("rates") if isinstance(item.get("rates"), dict) else item),
                                "source_reference": item.get("source_reference")
                                or "پیش‌نویس دریافت‌شده از فایل JSON زمان‌بندی‌شده (نیازمند تأیید کاربر)",
                            },
                            partial=False,
                        )
                        db.add(rs)
                        db.flush()
                        imported_draft_id = rs.id
                        break

    # Create in-app notification if not already created for this target year
    title = f"نرخ‌های حقوق سال {target_year}"
    message = "نرخ‌های سال بعد هنوز وارد یا تأیید نشده"
    existing_notif = db.scalar(
        select(m.Notification).where(
            m.Notification.company_id == company,
            m.Notification.title == title,
            m.Notification.read.is_(False),
        )
    )
    notified = False
    if existing_notif is None:
        db.add(
            m.Notification(
                company_id=company,
                title=title,
                message=message,
                read=False,
                version=1,
            )
        )
        db.flush()
        notified = True

    return {
        "notified": notified,
        "imported_draft_id": imported_draft_id,
        **reminder,
    }
