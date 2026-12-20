"""Resolve supported Persian report requests against the report catalog."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import InvalidInputError
from didban.reporting import standard, studio
from didban.reporting.explanations import Topic

PROPOSAL_VERSION = "1"
MAX_PROMPT_LENGTH = 500
_SCRIPT = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "‌": " ", "ـ": None})
_REQUEST_PREFIX = re.compile(r"^(?:(?:لطفا|لطفاً|گزارش|داشبورد) )+")
_REQUEST_SUFFIX = re.compile(r" (?:را نشان بده|رو نشون بده|را بده|رو بده)$")
_OPTIONAL_GROUPING = " بر اساس "
_GROUPS: dict[str, studio.Dimension] = {"شعبه": "branch_id", "تاریخ": "document_date"}
_GROUPABLE_SOURCES = frozenset({"sales", "purchase-invoices", "sales-discounts"})


def normalize_text(value: str) -> str:
    return " ".join(value.translate(_SCRIPT).strip("؟?!.، ").split())


_CATALOG: dict[str, standard.Kind] = {
    **{normalize_text(title): kind for kind, title in standard.TITLES.items()},
    "ترازنامه": "financial-position",
    "سود و زیان": "profit-and-loss",
    "جریان وجوه نقد": "cash-flow",
    normalize_text("سن بدهی‌ها"): "payables-aging",  # noqa: RUF001
    "سن بدهیها": "payables-aging",
    "صورتحساب های ثبت شدهٔ خرید": "purchase-invoices",
}
_ANALYSIS: dict[str, Topic] = {
    "تحلیل حاشیهٔ سود": "margin",
    "حاشیهٔ سود را توضیح بده": "margin",
    "تحلیل کسری نقد": "cash",
    "علت کسری نقد چیست": "cash",
    "ریسک پرداخت خرید": "purchasing",
    "ریسک وصول مطالبات": "collections",
}


def _request(value: str) -> tuple[str, bool]:
    plain = normalize_text(value)
    prefix = _REQUEST_PREFIX.match(plain)
    dashboard = prefix is not None and "داشبورد" in prefix[0].split()
    name = _REQUEST_SUFFIX.sub("", plain.removeprefix(prefix[0]) if prefix else plain)
    return name, dashboard


def _source(title: str) -> standard.Kind:
    kind = _CATALOG.get(title)
    if kind is None:
        raise InvalidInputError(
            "choose a supported report or provide a structured assistant request", field_name="text"
        )
    return kind


def report_kind(text: str) -> standard.Kind:
    name, _ = _request(text)
    return _source(name)


def analysis_topic(text: str) -> Topic | None:
    name, dashboard = _request(text)
    return None if dashboard else _ANALYSIS.get(name)


@dataclass(frozen=True)
class Proposal:
    interpretation_version: str
    definition: studio.Definition
    preview: standard.Report


def propose(session: Session, access: CompanyAccess, text: str, period: studio.Period) -> Proposal:
    access.require("reports", "create")
    request, dashboard = _request(text)
    title, separator, group = request.partition(_OPTIONAL_GROUPING)
    kind = _source(title)
    name = standard.TITLES[kind]
    widgets = []
    if separator:
        dimension = _GROUPS.get(group)
        if dimension is None or kind not in _GROUPABLE_SOURCES:
            raise InvalidInputError(
                "grouping is unavailable for this source or dimension", field_name="text"
            )
        widgets.append(
            studio.Widget(
                title=f"{name} بر اساس {group}",
                chart="line" if dashboard and dimension == "document_date" else "table",
                section=1,
                columns=["change_irr"],
                group_by=dimension,
            )
        )
    definition = studio.Definition(
        title=name,
        source=kind,
        period=period,
        presentation="dashboard" if dashboard else "report",
        widgets=widgets,
    )
    return Proposal(PROPOSAL_VERSION, definition, studio.preview(session, access, definition))
