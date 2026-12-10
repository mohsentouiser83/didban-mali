"""Pure, deterministic insight detectors over frozen snapshots.

Every number in a narrative must be traceable to the insight's metrics; `narrative_matches`
enforces this so no figure is invented or recalculated outside the stored evidence.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from .native_reporting_reasons import REASONS

DETECTOR_VERSION = "1"
SUMMARY_KEYS = ("revenue", "expense", "profit_before_tax")
LABELS = {
    "revenue": "درآمد",
    "expense": "هزینه",
    "profit_before_tax": "سود پیش از مالیات",
    "bank_balance": "نقد",
    "trade_receivable_balance": "مطالبات تجاری",
    "trade_payable_balance": "بدهی تجاری",
}
FALLBACK_REASON = "در گزارش موجود نیست"
_TO_PERSIAN = str.maketrans("0123456789,.", "۰۱۲۳۴۵۶۷۸۹٬٫")
_TO_ASCII = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫", "01234567890123456789.")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def fa(text: str) -> str:
    return text.translate(_TO_PERSIAN)


def money(value: Decimal) -> str:
    text = f"{int(value):,}" if value == value.to_integral_value() else f"{value:,}"
    return fa(text.lstrip("-")) + " ریال" + (" (منفی)" if value < 0 else "")


def _numbers(text: str) -> set[Decimal]:
    clean = text.translate(_TO_ASCII).replace("٬", "").replace(",", "")
    return {Decimal(token) for token in _NUMBER.findall(clean)}


def _flatten(value) -> list[str]:
    if isinstance(value, dict):
        return [text for item in value.values() for text in _flatten(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in _flatten(item)]
    return [] if value is None or isinstance(value, bool) else [str(value)]


def narrative_matches(narrative: str, metrics: dict) -> bool:
    allowed = set().union(*(_numbers(text) for text in _flatten(metrics))) if metrics else set()
    return _numbers(narrative) <= allowed


def _decimal(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _available(snapshot: dict) -> dict[str, Decimal]:
    result = {}
    for item in snapshot.get("metrics", []) or []:
        amount = _decimal(item.get("value"))
        if amount is not None and item.get("status") != "unavailable" and item.get("metric_key"):
            result[item["metric_key"]] = amount
    return result


def period_summary(snapshot: dict, previous: dict | None = None) -> dict | None:
    current = _available(snapshot)
    present = [key for key in SUMMARY_KEYS if key in current]
    if not present:
        return None
    as_of = snapshot.get("as_of")
    metrics: dict = {"as_of": as_of}
    parts = []
    severity = "info"
    for key in present:
        metrics[key] = str(current[key])
        parts.append(f"{LABELS[key]} {money(current[key])}")
    profit = current.get("profit_before_tax")
    if profit is not None and profit < 0:
        severity = "warning"
    changes = []
    prior = _available(previous) if previous else {}
    for key in present:
        if key not in prior:
            continue
        metrics["previous_" + key] = str(prior[key])
        if prior[key] == 0:
            continue
        pct = ((current[key] - prior[key]) / abs(prior[key]) * 100).quantize(Decimal("0.1"))
        metrics["change_pct_" + key] = str(pct)
        direction = "افزایش" if pct > 0 else "کاهش" if pct < 0 else "بدون تغییر"
        changes.append(
            f"{LABELS[key]} {fa(str(abs(pct)))}٪ {direction}" if pct else f"{LABELS[key]} {direction}"
        )
        if key == "profit_before_tax" and current[key] < prior[key]:
            severity = "warning"
    narrative = (
        "طبق گزارش ثابت دفتر اصلی"
        + (f" تا {fa(str(as_of))}" if as_of else "")
        + ": "
        + "؛ ".join(parts)
        + "."
    )
    if changes:
        narrative += " نسبت به دورهٔ قبل: " + "؛ ".join(changes) + "."
    return {
        "kind": "period_summary",
        "severity": severity,
        "title": "خلاصهٔ عملکرد دوره",
        "narrative": narrative,
        "metrics": metrics,
    }


def coverage_gaps(snapshot: dict) -> dict | None:
    items = {item.get("metric_key"): item for item in snapshot.get("metrics", []) or []}
    missing = []
    for key, label in LABELS.items():
        item = items.get(key)
        if (
            item is not None
            and _decimal(item.get("value")) is not None
            and item.get("status") != "unavailable"
        ):
            continue
        codes = list((item or {}).get("reason_codes") or [])
        reason = "، ".join(REASONS.get(code, code) for code in codes) or FALLBACK_REASON
        missing.append(
            {
                "metric_key": key,
                "label": (item or {}).get("label") or label,
                "reason_codes": codes,
                "reason": reason,
            }
        )
    if not missing:
        return None
    narrative = (
        "این شاخص‌ها در گزارش ثابت در دسترس نیستند و تحلیل آن‌ها انجام نشد: "
        + "؛ ".join(f"{row['label']} ({row['reason']})" for row in missing)
        + "."
    )
    return {
        "kind": "coverage_gaps",
        "severity": "warning",
        "title": "شاخص‌های نامشخص",
        "narrative": narrative,
        "metrics": {"count": len(missing), "missing": missing},
    }


def _point(value) -> tuple[Decimal | None, str | None]:
    if isinstance(value, dict):
        amount = next(
            (_decimal(value.get(k)) for k in ("balance", "amount", "value") if value.get(k) is not None), None
        )
        return amount, value.get("date")
    if isinstance(value, str):
        try:
            return None, date.fromisoformat(value).isoformat()
        except ValueError:
            return _decimal(value), None
    return _decimal(value), None


def liquidity(snapshot: dict) -> dict | None:
    limited = snapshot.get("status") == "limited"
    prefix = "known_dated_" if limited else ""
    minimum, minimum_date = _point(snapshot.get(prefix + "minimum"))
    deficit, deficit_date = _point(snapshot.get(prefix + "first_deficit"))
    has_deficit = snapshot.get(prefix + "first_deficit") is not None
    if minimum is None and not has_deficit:
        return None
    as_of = snapshot.get("as_of")
    metrics: dict = {
        "as_of": as_of,
        "status": snapshot.get("status"),
        "scope": "known_dated_flows" if limited else "declared_complete_obligations",
    }
    scope = (
        "پیش‌بینی محدود است و فقط جریان‌های تاریخ‌دار شناخته‌شده را پوشش می‌دهد"
        if limited
        else "پیش‌بینی بر مبنای تعهدات اعلام‌شدهٔ کامل است"
    )
    parts = [scope]
    if minimum is not None:
        metrics["minimum"] = str(minimum)
        metrics["minimum_date"] = minimum_date
        parts.append("کمترین موجودی " + money(minimum) + (f" در {fa(minimum_date)}" if minimum_date else ""))
    if has_deficit:
        metrics["first_deficit"] = str(deficit) if deficit is not None else None
        metrics["first_deficit_date"] = deficit_date
        parts.append(
            "نخستین کسری"
            + (f" {money(deficit)}" if deficit is not None else "")
            + (f" در {fa(deficit_date)}" if deficit_date else "")
        )
    else:
        parts.append("در افق پیش‌بینی کسری دیده نمی‌شود")
    severity = (
        "alert" if has_deficit or (minimum is not None and minimum < 0) else "warning" if limited else "info"
    )
    return {
        "kind": "liquidity",
        "severity": severity,
        "title": "وضعیت نقدینگی پیش‌بینی‌شده",
        "narrative": "؛ ".join(parts) + (f" (مبنا تا {fa(str(as_of))})" if as_of else "") + ".",
        "metrics": metrics,
        "reason_codes": list(snapshot.get("reason_codes") or []),
    }


def statement_insights(snapshot: dict, previous: dict | None = None) -> list[dict]:
    return [item for item in (period_summary(snapshot, previous), coverage_gaps(snapshot)) if item]


def forecast_insights(snapshot: dict) -> list[dict]:
    return [item for item in (liquidity(snapshot),) if item]
