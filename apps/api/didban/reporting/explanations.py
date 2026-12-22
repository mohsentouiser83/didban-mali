"""Financial answers from authorized reporting and forecast evidence."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Literal

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError
from didban.ledger.journal_inputs import digest
from didban.ledger.ledger_reports import Filters
from didban.ledger.statement_rows import ReportRow
from didban.reporting import collection_review, commercial_review, operational, readiness, standard
from didban.treasury import forecast, liquidity

Topic = Literal["margin", "cash", "purchasing", "collections"]
Status = Literal["available", "limited", "unavailable"]
TITLES: dict[Topic, str] = {
    "margin": "تحلیل حاشیهٔ سود",
    "cash": "تحلیل کسری نقد",
    "purchasing": "ریسک پرداخت خرید",
    "collections": "ریسک وصول مطالبات",
}
_AGING_REPORT: dict[Topic, operational.Kind] = {
    "purchasing": "payables-aging",
    "collections": "receivables-aging",
}
_CASH_MODULES = (*readiness.CashModules, "settlements", "sales", "purchasing", "counterparties")
_POLICY_VERSION = 1
_DRIVER_LIMIT = 5


@dataclass(frozen=True)
class Fact:
    key: str
    label: str
    amount_irr: str | None
    source_path: str
    day: date | None = None
    source_id: uuid.UUID | None = None
    reason: str | None = None
    position: int | None = None


@dataclass(frozen=True)
class Explanation:
    topic: Topic
    title: str
    as_of: date
    start_date: date | None
    status: Status
    text: str
    facts: tuple[Fact, ...]
    coverage_limits: tuple[str, ...]
    source_version: str
    policy_version: int = _POLICY_VERSION


def authorize(access: CompanyAccess, topic: Topic) -> None:
    access.require("financial_explanations", "view")
    modules = ()
    if topic == "cash":
        modules = _CASH_MODULES
    elif topic in _AGING_REPORT:
        modules = operational.MODULES[_AGING_REPORT[topic]]
    for module in modules:
        access.require(module, "view")


def require_cutoff(as_of: date) -> None:
    if as_of > datetime.now(liquidity.TEHRAN).date():
        raise InvalidInputError("provide a current or past analysis cutoff", field_name="as_of")


def _answer(
    topic: Topic,
    as_of: date,
    status: Status,
    text: str,
    facts: tuple[Fact, ...],
    limits: tuple[str, ...],
    *,
    source_version: str | None = None,
    start_date: date | None = None,
) -> Explanation:
    version = digest(
        (
            _POLICY_VERSION,
            topic,
            as_of,
            start_date,
            status,
            text,
            limits,
            [asdict(fact) for fact in facts],
            source_version,
        )
    )
    return Explanation(
        topic, TITLES[topic], as_of, start_date, status, text, facts, limits, version
    )


def _margin(session: Session, access: CompanyAccess, as_of: date) -> Explanation:
    filters = readiness.month_to_date(session, access, as_of)
    if filters is None:
        return _answer(
            "margin",
            as_of,
            "unavailable",
            "برای تاریخ انتخاب‌شده ماه مالی ثبت نشده است.",
            (),
            ("income_period_unavailable",),
        )
    report = standard.run(session, access, "profit-and-loss", filters)
    source = commercial_review.report_url(access, report)
    value = commercial_review.margin(access, report)
    limits = (*value.coverage_limits, "price_volume_mix_not_attributed")
    facts = (
        Fact("revenue", "درآمد ثبت‌شده", value.revenue_irr, source),
        Fact("cost_of_sales", "بهای تمام‌شدهٔ فروش", value.cost_of_sales_irr, source),
        Fact("gross_profit", "سود ناخالص", value.gross_profit_irr, source),
        *(
            Fact(
                "margin_account",
                row.label,
                row.contribution_irr,
                row.evidence_path,
                source_id=row.account_id,
            )
            for row in value.drivers[:_DRIVER_LIMIT]
        ),
    )
    return _answer(
        "margin",
        as_of,
        "limited",
        "سود ناخالص بر اساس درآمد و بهای ثبت‌شده در دفتر کل محاسبه شده است. "
        "اثر جداگانهٔ قیمت، حجم و ترکیب فروش به تحلیل ردیف‌های فروش نیاز دارد.",
        facts,
        limits,
        source_version=report.source_version,
        start_date=report.basis.start_date,
    )


def _invoice_risk(
    session: Session, access: CompanyAccess, topic: Topic, as_of: date
) -> Explanation:
    kind = _AGING_REPORT[topic]
    report = standard.run(session, access, kind, Filters(None, as_of, as_of, None))
    source = commercial_review.report_url(access, report)
    limits = tuple(item.code for item in report.coverage)
    if "missing_period" in limits:
        return _answer(
            topic,
            as_of,
            "unavailable",
            "در تاریخ بررسی دورهٔ مالی ثبت نشده است.",
            (),
            limits,
            source_version=report.source_version,
        )
    groups = [row for section in report.sections[1:] for row in section.rows]
    unknown = [row for row in groups if row.status == "no_due_date"]
    overdue = [row for row in groups if row.document_date and row.document_date < as_of]
    priorities = sorted(overdue, key=lambda row: (row.document_date, -int(row.closing_irr or 0)))
    priorities.extend(sorted(unknown, key=lambda row: -int(row.closing_irr or 0)))
    facts = (
        Fact("open_total", "ماندهٔ باز", _invoice_total(groups), source),
        Fact("overdue_total", "ماندهٔ گذشته از سررسید", _invoice_total(overdue), source),
        Fact("undated_total", "ماندهٔ بدون سررسید", _invoice_total(unknown), source),
        *(
            Fact(
                "invoice_to_review",
                row.reference or row.label,
                row.closing_irr,
                source,
                row.document_date,
                row.source_id,
                "missing_due_date" if row.status == "no_due_date" else "overdue",
            )
            for row in priorities[:_DRIVER_LIMIT]
        ),
    )
    text = (
        "مبالغ از ماندهٔ صورت‌حساب‌های باز تا تاریخ بررسی به دست آمده‌اند. "
        "ماندهٔ بدون سررسید جداگانه آمده است."
    )
    version = report.source_version
    if topic == "collections":
        collection = collection_review.read(session, access, as_of, limit=_DRIVER_LIMIT)
        facts += _collection_facts(access, collection)
        version = digest((version, collection.source_version))
        text += " قول پرداخت و سابقهٔ وصول در اولویت پیگیری مشخص شده‌اند."
    else:
        text += " دامنهٔ این مانده، تعهدات خرید دارای صورت‌حساب است."
        limits += ("uninvoiced_purchase_commitments_excluded",)
    return _answer(
        topic,
        as_of,
        "limited" if limits else "available",
        text,
        facts,
        limits,
        source_version=version,
    )


def _collection_facts(
    access: CompanyAccess, collection: collection_review.Review,
) -> tuple[Fact, ...]:
    path = (
        f"/api/companies/{access.company_id}/financial-review/collections-priority"
        f"?as_of={collection.as_of}&source_version={collection.source_version}"
    )
    promises = tuple(
        Fact(
            "customer_payment_promise", row.item.invoice_reference,
            promise.promised_amount if promise.currency_code == "IRR" else None,
            promise.source_path, promise.promised_on, row.item.invoice_id, row.priority,
        )
        for row in collection.rows
        if (promise := row.payment_evidence) is not None and promise.status == "recorded"
    )
    return (
        Fact("collection_priority", "اولویت پیگیری وصول", collection.total_open_irr, path),
        *promises,
    )


def _invoice_total(rows: list[ReportRow]) -> str | None:
    if any(row.closing_irr is None for row in rows):
        return None
    return str(sum(int(row.closing_irr or 0) for row in rows))


def _driver_key(row: forecast.Driver) -> tuple[int, str, str, int]:
    return (-int(row.amount_irr or 0), row.kind, str(row.source_id), row.position or 0)


def _cash(session: Session, access: CompanyAccess, as_of: date) -> Explanation:
    cash = forecast.forecast(session, access, as_of=as_of)
    base = cash.baseline
    source = f"/api/companies/{access.company_id}/liquidity/forecast?as_of={as_of}"
    limits = (*base.coverage_limits, *cash.unavailable_sources)
    breaches = (base.first_floor_shortfall, base.first_negative_cash)
    first = min((breach.day for breach in breaches if breach), default=None)
    due = [
        driver
        for day in base.days
        if first is not None and day.day <= first
        for driver in day.drivers
        if driver.direction == "outflow"
    ]
    drivers = sorted(due or base.unknown_drivers, key=_driver_key)
    source_version = digest(
        (
            asdict(cash.opening),
            asdict(cash.floor),
            cash.profile,
            cash.policy_version,
            [asdict(row) for day in base.days for row in sorted(day.drivers, key=_driver_key)],
            [asdict(row) for row in sorted(base.unknown_drivers, key=_driver_key)],
            limits,
        )
    )
    facts = (
        Fact("usable_cash", "وجه نقد قابل‌استفاده در تاریخ بررسی", cash.opening.usable_irr, source),
        Fact("operating_floor", "حداقل نقد عملیاتی", cash.floor.floor_irr, source),
        Fact(
            "known_inflow",
            "دریافت تاریخ‌دار در بازه",
            str(sum(int(day.known_inflow_irr) for day in base.days)),
            source,
        ),
        Fact(
            "known_outflow",
            "پرداخت تاریخ‌دار در بازه",
            str(sum(int(day.known_outflow_irr) for day in base.days)),
            source,
        ),
        Fact("projected_close", "ماندهٔ پایان بازه", base.closing_irr, source, base.days[-1].day),
        Fact(
            "lowest_balance",
            "کمترین ماندهٔ پیش‌بینی‌شده",
            base.lowest_balance.amount_irr if base.lowest_balance else None,
            source,
            base.lowest_balance.day if base.lowest_balance else None,
        ),
        *(
            Fact(key, label, breach.amount_irr, source, breach.day)
            for breach, key, label in zip(
                breaches,
                ("floor_shortfall", "negative_cash"),
                ("کسری نسبت به حداقل نقد عملیاتی", "کسری نقد زیر صفر"),
                strict=True,
            )
            if breach is not None
        ),
        *(
            Fact(
                row.kind,
                row.reference,
                row.amount_irr,
                source,
                row.expected_date or row.due_date,
                row.source_id,
                row.missing,
                row.position,
            )
            for row in drivers[:_DRIVER_LIMIT]
        ),
    )
    if base.closing_irr is None:
        text = (
            "با پوشش موجود، محاسبهٔ ماندهٔ کامل و تعیین تاریخ کسری نقد ممکن نیست. "
            "جریان‌های تاریخ‌دار جداگانه آمده‌اند."
        )
    elif first is not None:
        text = (
            "کسری بر مبنای وجه نقد تأیید‌شده و جریان‌های تاریخ‌دار مدل محاسبه شده است. "
            "پرداخت‌های اصلی تا روز اولین کسری نیز آمده‌اند."
        )
    else:
        text = "در جریان‌های مدل‌شدهٔ این بازه کسری شناسایی نشد. منابع خارج از پوشش جداگانه مشخص‌اند."
    return _answer(
        "cash",
        as_of,
        "limited" if limits else "available",
        text,
        facts,
        limits,
        source_version=source_version,
        start_date=base.days[0].day,
    )


def explain(
    session: Session,
    access: CompanyAccess,
    topic: Topic,
    as_of: date,
    *,
    source_version: str | None = None,
) -> Explanation:
    authorize(access, topic)
    require_cutoff(as_of)
    if topic == "margin":
        answer = _margin(session, access, as_of)
    elif topic == "cash":
        answer = _cash(session, access, as_of)
    else:
        answer = _invoice_risk(session, access, topic, as_of)
    if source_version is not None and source_version != answer.source_version:
        raise ConflictError(
            "analysis evidence changed; review its current version", field_name="source_version"
        )
    return answer
