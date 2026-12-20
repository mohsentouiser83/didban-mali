"""Export the reviewed sales margin variance with its exact analytical effects."""

# ruff: noqa: RUF001 - intentional Persian localization

from __future__ import annotations

from fractions import Fraction

from didban.reporting import margin_variance
from didban.workbooks.exports import ExportTable, display_amount

_EFFECT_LABELS: dict[margin_variance.Effect, str] = {
    "price": "اثر قیمت",
    "volume": "اثر حجم",
    "mix": "اثر ترکیب فروش",
    "unit_cost": "اثر بهای واحد",
    "assortment": "اثر تحویل فقط در یک دوره",
}
_STATES = {
    "comparable": "دارای تحویل در هر دو دوره",
    "current_only": "دارای تحویل در دورهٔ جاری",
    "comparison_only": "دارای تحویل در دورهٔ مبنا",
}
_COVERAGE = {
    "branch_scope": "محدود به شعبه‌های مجاز",
    "branch_filter": "محدود به شعبهٔ انتخابی",
    "confidential_scope": "محدود به اسناد مجاز",
    "missing_period": "دورهٔ مالی بخشی از بازه ثبت نشده است",
    "initial_delivery_cost_basis": "بهای اولیهٔ تحویل بر مبنای مصرف موجودی",
    "embedded_discounts_in_recorded_prices": "تخفیف مستتر در قیمت در اثر قیمت لحاظ می‌شود",
    "booked_discounts_account_60103": "تخفیف مستقل ثبت‌شده در حساب 60103",
    "some_delivery_evidence_unavailable": "شواهد بخشی از تحویل‌ها در دسترس نیست",
    "different_period_durations": "طول دوره‌ها متفاوت است",
    "overlapping_periods": "دوره‌ها هم‌پوشانی دارند",
    "different_branch_scopes": "شعبه‌های دو دوره متفاوت‌اند",
}


def _amount(raw: str | None, unit: str) -> str | None:
    return display_amount(raw, unit) if raw is not None else None


def _exact(value: margin_variance.Amount | None, unit: str) -> str | None:
    if value is None:
        return None
    amount = Fraction(int(value.exact_numerator), int(value.exact_denominator))
    return str(amount / 10 if unit == "IRT" else amount)


def variance_table(result: margin_variance.Variance, unit: str) -> ExportTable:
    previous, current = result.comparison, result.current
    effects = result.delivery_effects_irr or {}
    return ExportTable(
        (
            "کالا",
            "شناسهٔ کالا",
            "واحد",
            "پوشش تحویل",
            "مقدار مبنا",
            "مقدار جاری",
            "درآمد مبنا",
            "درآمد جاری",
            "بهای مبنا",
            "بهای جاری",
            "تغییر سود تحویل",
            *(_EFFECT_LABELS[key] for key in margin_variance.EFFECTS),
            *(f"مقدار دقیق {_EFFECT_LABELS[key]}" for key in margin_variance.EFFECTS),
        ),
        (
            (
                item.item_name,
                item.item_id,
                item.unit,
                _STATES[item.state],
                item.comparison_quantity,
                item.current_quantity,
                _amount(item.comparison_revenue_irr, unit),
                _amount(item.current_revenue_irr, unit),
                _amount(item.comparison_cost_irr, unit),
                _amount(item.current_cost_irr, unit),
                _amount(item.margin_change_irr, unit),
                *(
                    _amount(value.irr if (value := item.effects[key]) else None, unit)
                    for key in margin_variance.EFFECTS
                ),
                *(_exact(item.effects[key], unit) for key in margin_variance.EFFECTS),
            )
            for item in result.items
        ),
        (
            ("شروع دورهٔ مبنا", previous.start_date),
            ("پایان دورهٔ مبنا", previous.end_date),
            ("شروع دورهٔ جاری", current.start_date),
            ("پایان دورهٔ جاری", current.end_date),
            ("شناسهٔ شعبه", current.branch_id),
            ("واحد مبلغ", "تومان" if unit == "IRT" else "ریال"),
            ("اثر انگشت نسخه", result.source_version),
            ("نسخهٔ سیاست", result.policy_version),
            ("روش گرد کردن", "توزیع باقی‌مانده بر مبنای بزرگ‌ترین جزء کسری در هر کالا"),
            ("پوشش", "، ".join(_COVERAGE.get(code, code) for code in result.coverage_limits)),
            ("سود ناخالص دفتر در دورهٔ مبنا", _amount(previous.ledger_margin_irr, unit)),
            ("سود ناخالص دفتر در دورهٔ جاری", _amount(current.ledger_margin_irr, unit)),
            ("تغییر سود ناخالص دفتر", _amount(result.ledger_margin_change_irr, unit)),
            ("تغییر سود تحویل", _amount(result.delivery_margin_change_irr, unit)),
            ("اثر تخفیف ثبت‌شده", _amount(result.booked_discount_change_irr, unit)),
            ("اثر برگشت فروش", _amount(result.sales_return_change_irr, unit)),
            ("اثر تعدیل بعدی بهای خرید", _amount(result.late_purchase_cost_change_irr, unit)),
            ("سایر تغییرات دفتر", _amount(result.other_ledger_change_irr, unit)),
            *((label, _amount(effects.get(key), unit)) for key, label in _EFFECT_LABELS.items()),
        ),
    )
