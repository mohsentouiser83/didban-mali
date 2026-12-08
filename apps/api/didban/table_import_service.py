"""AI-guided column mapping for arbitrary Excel/CSV table imports."""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Sequence

from .errors import DomainError, require
from .ingestion import normalized
from .model_gateway import ModelGateway, configured_gateway


@dataclass(frozen=True)
class TargetFieldDef:
    key: str
    label: str
    required: bool = False
    description: str = ""
    aliases: tuple[str, ...] = ()


TABLE_IMPORT_TARGETS: dict[str, tuple[TargetFieldDef, ...]] = {
    "dimensions": (
        TargetFieldDef(
            key="name",
            label="نام بُعد",
            required=True,
            description="نام یا عنوان پروژه، شعبه یا مرکز هزینه",
            aliases=("نام", "عنوان", "نام بعد", "عنوان بعد", "name", "title"),
        ),
        TargetFieldDef(
            key="kind",
            label="نوع بُعد",
            required=False,
            description="نوع بُعد (پروژه، شعبه یا مرکز هزینه)",
            aliases=("نوع", "نوع بعد", "دسته", "kind", "type"),
        ),
    ),
    "employees": (
        TargetFieldDef(
            key="employee_code",
            label="کد پرسنلی",
            required=True,
            description="کد یا شماره پرسنلی یکتا",
            aliases=("کد پرسنلی", "کد کارمندی", "شماره پرسنلی", "کد", "employee_code", "code"),
        ),
        TargetFieldDef(
            key="full_name",
            label="نام و نام خانوادگی",
            required=False,
            description="نام کامل کارمند در یک ستون",
            aliases=("نام و نام خانوادگی", "نام کامل", "full_name"),
        ),
        TargetFieldDef(
            key="first_name",
            label="نام",
            required=False,
            description="نام کوچک کارمند",
            aliases=("نام", "first_name"),
        ),
        TargetFieldDef(
            key="last_name",
            label="نام خانوادگی",
            required=False,
            description="نام خانوادگی یا شهرت کارمند",
            aliases=("نام خانوادگی", "فامیلی", "شهرت", "last_name"),
        ),
        TargetFieldDef(
            key="national_id",
            label="کد ملی",
            required=False,
            description="کد ملی یا شناسه ملی ۱۰ رقمی",
            aliases=("کد ملی", "شناسه ملی", "شماره ملی", "national_id"),
        ),
        TargetFieldDef(
            key="job_title",
            label="عنوان شغلی",
            required=False,
            description="سمت یا عنوان شغلی",
            aliases=("عنوان شغلی", "سمت", "شغل", "job_title"),
        ),
        TargetFieldDef(
            key="department",
            label="واحد / دپارتمان",
            required=False,
            description="نام واحد سازمانی یا دپارتمان",
            aliases=("واحد", "دپارتمان", "بخش", "department"),
        ),
        TargetFieldDef(
            key="phone",
            label="تلفن / موبایل",
            required=False,
            description="شماره تماس یا موبایل",
            aliases=("تلفن", "موبایل", "شماره تماس", "phone"),
        ),
        TargetFieldDef(
            key="iban",
            label="شماره شبا",
            required=False,
            description="شماره شبا بانکی (IR...)",
            aliases=("شبا", "شماره شبا", "iban"),
        ),
        TargetFieldDef(
            key="bank_name",
            label="نام بانک",
            required=False,
            description="نام بانک عامل",
            aliases=("بانک", "نام بانک", "bank_name"),
        ),
        TargetFieldDef(
            key="account_number",
            label="شماره حساب",
            required=False,
            description="شماره حساب بانکی کارمند",
            aliases=("شماره حساب", "حساب", "account_number"),
        ),
        TargetFieldDef(
            key="children_count",
            label="تعداد فرزند",
            required=False,
            description="تعداد فرزندان تحت تکفل",
            aliases=("تعداد فرزند", "اولاد", "فرزندان", "children"),
        ),
    ),
    "contracts": (
        TargetFieldDef(
            key="contract_number",
            label="شماره قرارداد",
            required=True,
            description="شماره یکتای قرارداد کارمند",
            aliases=("شماره قرارداد", "شماره", "contract_number"),
        ),
        TargetFieldDef(
            key="employee_code",
            label="کد پرسنلی / کارمند",
            required=True,
            description="کد پرسنلی، شناسه یا نام کامل کارمند",
            aliases=("کد پرسنلی", "کد کارمند", "کارمند", "employee_code"),
        ),
        TargetFieldDef(
            key="contract_type",
            label="نوع قرارداد",
            required=False,
            description="تمام‌وقت، پاره‌وقت، ساعتی یا پروژه‌ای",
            aliases=("نوع قرارداد", "نوع", "contract_type"),
        ),
        TargetFieldDef(
            key="start_date",
            label="تاریخ شروع",
            required=False,
            description="تاریخ شروع قرارداد",
            aliases=("تاریخ شروع", "شروع", "start_date"),
        ),
        TargetFieldDef(
            key="end_date",
            label="تاریخ پایان",
            required=False,
            description="تاریخ پایان قرارداد",
            aliases=("تاریخ پایان", "پایان", "end_date"),
        ),
        TargetFieldDef(
            key="base_salary",
            label="حقوق پایه",
            required=False,
            description="مبلغ حقوق پایه",
            aliases=("حقوق پایه", "حقوق", "base_salary"),
        ),
    ),
    "counterparty_statement": (
        TargetFieldDef(
            key="date",
            label="تاریخ",
            required=False,
            description="تاریخ ردیف صورت‌حساب",
            aliases=("تاریخ", "date"),
        ),
        TargetFieldDef(
            key="reference",
            label="شماره مدرک / سند",
            required=False,
            description="شماره سند، فاکتور یا مدرک",
            aliases=("شماره", "مدرک", "سند", "فاکتور", "reference", "ref"),
        ),
        TargetFieldDef(
            key="debit",
            label="بدهکار",
            required=False,
            description="مبلغ بدهکار",
            aliases=("بدهکار", "debit"),
        ),
        TargetFieldDef(
            key="credit",
            label="بستانکار",
            required=False,
            description="مبلغ بستانکار",
            aliases=("بستانکار", "credit"),
        ),
        TargetFieldDef(
            key="amount",
            label="مبلغ",
            required=False,
            description="مبلغ یک‌ستونه (مثبت/منفی) در صورت نبود بدهکار و بستانکار",
            aliases=("مبلغ", "amount"),
        ),
        TargetFieldDef(
            key="description",
            label="شرح / توضیحات",
            required=False,
            description="شرح یا توضیحات ردیف",
            aliases=("شرح", "توضیحات", "description", "desc"),
        ),
    ),
    "inventory_items": (
        TargetFieldDef(
            key="name",
            label="نام کالا / خدمت",
            required=True,
            description="نام کالا یا خدمت",
            aliases=("نام کالا", "نام", "عنوان", "name"),
        ),
        TargetFieldDef(
            key="item_kind",
            label="نوع قلم",
            required=False,
            description="کالا (goods) یا خدمت (service)",
            aliases=("نوع", "نوع قلم", "item_kind"),
        ),
        TargetFieldDef(
            key="base_unit",
            label="واحد پایه",
            required=False,
            description="واحد شمارش مانند عدد، کیلوگرم، بسته",
            aliases=("واحد", "واحد پایه", "base_unit"),
        ),
    ),
    "inventory_warehouses": (
        TargetFieldDef(
            key="name",
            label="نام انبار",
            required=True,
            description="نام یا عنوان انبار",
            aliases=("نام انبار", "نام", "عنوان", "name"),
        ),
    ),
    "cheques": (
        TargetFieldDef(
            key="number",
            label="شماره چک",
            required=True,
            description="شماره برگه چک",
            aliases=("شماره چک", "شماره برگه", "شماره", "number"),
        ),
        TargetFieldDef(
            key="sayad_id",
            label="شناسه صیادی",
            required=False,
            description="شناسه ۱۶ رقمی صیادی چک",
            aliases=("شناسه صیادی", "صیادی", "sayad_id"),
        ),
        TargetFieldDef(
            key="direction",
            label="جهت چک",
            required=True,
            description="دریافتنی یا صادره",
            aliases=("نوع چک", "نوع", "جهت", "direction"),
        ),
        TargetFieldDef(
            key="bank_name",
            label="نام بانک",
            required=True,
            description="نام بانک صادرکننده یا عامل",
            aliases=("نام بانک", "بانک", "bank_name"),
        ),
        TargetFieldDef(
            key="bank_account",
            label="شماره حساب بانکی",
            required=True,
            description="شماره حساب بانکی مرتبط با چک",
            aliases=("شماره حساب بانکی", "شماره حساب", "حساب بانکی", "bank_account"),
        ),
        TargetFieldDef(
            key="party_id",
            label="طرف حساب",
            required=True,
            description="نام یا شناسه طرف حساب چک",
            aliases=("طرف حساب", "شناسه طرف حساب", "party_id"),
        ),
        TargetFieldDef(
            key="amount",
            label="مبلغ چک",
            required=True,
            description="مبلغ عددی چک",
            aliases=("مبلغ چک", "مبلغ", "amount", "مبلغ ریال", "مبلغ تومان"),
        ),
        TargetFieldDef(
            key="unit",
            label="واحد مبلغ",
            required=False,
            description="ریال (IRR) یا تومان (TOMAN)",
            aliases=("واحد مبلغ", "واحد", "unit", "currency"),
        ),
        TargetFieldDef(
            key="issue_date",
            label="تاریخ صدور / دریافت",
            required=True,
            description="تاریخ صدور یا دریافت چک (YYYY-MM-DD)",
            aliases=("تاریخ صدور", "تاریخ دریافت", "تاریخ صدور یا دریافت", "صدور", "issue_date"),
        ),
        TargetFieldDef(
            key="due_date",
            label="تاریخ سررسید",
            required=True,
            description="تاریخ سررسید چک (YYYY-MM-DD)",
            aliases=("سررسید", "تاریخ سررسید", "due_date"),
        ),
    ),
    "chart_of_accounts": (
        TargetFieldDef(
            key="code",
            label="کد حساب",
            required=True,
            description="کد متنی حساب در کدینگ",
            aliases=("کد حساب", "کد", "code", "شماره حساب"),
        ),
        TargetFieldDef(
            key="name",
            label="نام حساب",
            required=True,
            description="عنوان یا نام حساب",
            aliases=("نام حساب", "عنوان حساب", "نام", "عنوان", "شرح حساب", "name", "title"),
        ),
        TargetFieldDef(
            key="nature",
            label="ماهیت حساب",
            required=False,
            description="بدهکار (debit)، بستانکار (credit)، شناور (floating) یا خنثی (none)",
            aliases=("ماهیت", "ماهیت حساب", "nature"),
        ),
        TargetFieldDef(
            key="level",
            label="سطح حساب",
            required=False,
            description="گروه (group)، کل (general)، معین (subsidiary) یا تفصیلی (detail)",
            aliases=("سطح", "سطح حساب", "level"),
        ),
        TargetFieldDef(
            key="parent_code",
            label="کد حساب بالادست",
            required=False,
            description="کد حساب والد در ساختار درختی کدینگ",
            aliases=("کد بالادست", "کد حساب بالادست", "بالادست", "parent_code"),
        ),
        TargetFieldDef(
            key="active",
            label="وضعیت فعال",
            required=False,
            description="فعال یا غیرفعال بودن حساب",
            aliases=("فعال", "وضعیت", "active"),
        ),
        TargetFieldDef(
            key="accepts_dimension",
            label="مرکزپذیری",
            required=False,
            description="امکان اتصال حساب به پروژه، شعبه یا مرکز هزینه",
            aliases=("مرکزپذیری", "مرکز پذیری", "مرکزپذیر", "مرکز پذیر", "accepts_dimension"),
        ),
    ),
}


def heuristic_column_mapping(
    headers: Sequence[str],
    fields: Sequence[TargetFieldDef],
) -> dict[str, str]:
    """Deterministic fallback when the AI model gateway is unconfigured or unavailable."""
    normalized_headers = [(h, normalized(h)) for h in headers]
    mapping: dict[str, str] = {}
    used_headers: set[str] = set()

    # Exact alias pass first
    for field in fields:
        candidates = [normalized(a) for a in (field.key, field.label, *field.aliases)]
        for original_h, norm_h in normalized_headers:
            if original_h in used_headers:
                continue
            if norm_h in candidates:
                mapping[field.key] = original_h
                used_headers.add(original_h)
                break

    # Substring pass for remaining unmapped fields
    for field in fields:
        if field.key in mapping:
            continue
        candidates = [normalized(a) for a in (field.label, *field.aliases) if len(normalized(a)) >= 2]
        for alias in candidates:
            matched = next(
                (
                    original_h
                    for original_h, norm_h in normalized_headers
                    if original_h not in used_headers and alias in norm_h
                ),
                None,
            )
            if matched:
                mapping[field.key] = matched
                used_headers.add(matched)
                break

    return mapping


async def map_table_columns_with_ai(
    *,
    company_id: str,
    actor_id: str,
    target_type: str,
    headers: Sequence[str],
    sample_rows: Sequence[Sequence[object]] = (),
    custom_fields: Sequence[TargetFieldDef] | None = None,
    gateway: ModelGateway | None = None,
) -> dict:
    """Resolve spreadsheet column headers to target table fields using AI with heuristic fallback."""
    fields = tuple(custom_fields) if custom_fields else TABLE_IMPORT_TARGETS.get(target_type)
    require(bool(fields), "invalid_import_target", "نوع جدول مقصد معتبر نیست.")
    assert fields is not None

    clean_headers = [str(h)[:200] for h in headers[:60] if str(h).strip()]
    require(bool(clean_headers), "empty_headers", "ستونی برای نگاشت ارسال نشده است.")

    sanitized_samples = [
        [str(cell)[:120] if cell is not None else "" for cell in row[: len(clean_headers)]]
        for row in sample_rows[:5]
    ]

    active_gateway = gateway or configured_gateway()
    fallback = heuristic_column_mapping(clean_headers, fields)

    if not active_gateway.config.enabled or not active_gateway.config.api_key:
        return {
            "target_type": target_type,
            "mapping": fallback,
            "source": "heuristic_fallback",
            "model_state": "unavailable",
            "reason_code": "model_unconfigured",
            "fields": [
                {"key": f.key, "label": f.label, "required": f.required, "description": f.description}
                for f in fields
            ],
        }

    evidence = {
        "target_type": target_type,
        "target_fields": [f.key for f in fields],
        "field_definitions": [
            {
                "key": f.key,
                "label": f.label,
                "required": f.required,
                "description": f.description,
            }
            for f in fields
        ],
        "headers": clean_headers,
        "sample_rows": sanitized_samples,
        "source_refs": ["table:headers"],
    }
    digest = sha256(
        json.dumps(
            {
                "actor_id": actor_id,
                "target_type": target_type,
                "target_fields": evidence["target_fields"],
                "headers": clean_headers,
                "sample_rows": sanitized_samples,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode()
    ).hexdigest()
    request_key = f"tblmap:{digest[:48]}"

    try:
        result = await active_gateway.invoke(
            company_id=company_id,
            actor_id=actor_id,
            purpose="map_table_columns",
            evidence=evidence,
            request_key=request_key,
        )
    except DomainError as exc:
        return {
            "target_type": target_type,
            "mapping": fallback,
            "source": "heuristic_fallback",
            "model_state": "unavailable",
            "reason_code": exc.code,
            "fields": evidence["field_definitions"],
        }

    if result.get("state") != "completed":
        return {
            "target_type": target_type,
            "mapping": fallback,
            "source": "heuristic_fallback",
            "model_state": result.get("state", "unavailable"),
            "reason_code": result.get("reason_code"),
            "fields": evidence["field_definitions"],
        }

    ai_mapping = {
        pair["field"]: pair["header"]
        for pair in result["proposal"]["mappings"]
        if pair["field"] in evidence["target_fields"] and pair["header"] in clean_headers
    }
    return {
        "target_type": target_type,
        "mapping": ai_mapping,
        "source": "ai",
        "model_state": "completed",
        "reason_code": None,
        "model_request_id": result.get("request_id"),
        "fields": evidence["field_definitions"],
    }
