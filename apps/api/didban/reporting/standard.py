"""One definition and snapshot identity for report reads, evidence and exports."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date
from typing import Literal, cast

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger import ledger_reports, statement_rows
from didban.ledger.journal_inputs import digest
from didban.reporting import operational

type Kind = statement_rows.Kind | operational.Kind
TITLES: dict[Kind, str] = {**statement_rows.TITLES, **operational.TITLES}
_POLICY = "standard_reports_v1"
_COVERAGE = {
    "branch_scope": "پوشش محدود به شعبه‌های مجاز است",
    "confidential_scope": "اسناد محرمانهٔ خارج از سطح دسترسی حذف شده‌اند",
    "missing_period": "بخشی از بازه دورهٔ مالی ثبت‌شده ندارد",
    "branch_filter": "گزارش محدود به شعبهٔ انتخابی است",
    "management_presentation": "مبنای مدیریتی دفتر کل. افشا‌های قانونی و تأیید حسابرس پوشش داده نشده‌اند",  # noqa: E501
    "missing_cash_mapping": "حساب صندوق یا بانک نگاشت نشده است",
    "cash_equivalents_unverified": (
        "پوشش معادل‌های نقد، وجوه محدود و تاریخچهٔ نگاشت نیاز به بررسی دارد"
    ),
    "unclassified_cash_flows": "طبقه‌بندی بخشی از گردش نقد از شواهد موجود قابل‌اثبات نیست",
    "missing_invoice_due_date": "برخی صورت‌حساب‌ها سررسید ثبت‌شده ندارند",  # noqa: RUF001
    "purchase_invoice_face_amounts": "مبلغ ثبت اولیهٔ صورت‌حساب، با اقلام مالیاتی و پیش از تسویه",
    "initial_delivery_margin_only": "بهای اولیهٔ تحویل، پیش از برگشت و تعدیل بهای تمام‌شده",
    "owned_stock_gross_value": "موجودی ملکی به بهای ناخالص، پیش از کسر ذخیرهٔ کاهش ارزش",
    "check_status_at_calculation": "وضعیت فعلی چک‌ها با فیلتر تاریخ سررسید",  # noqa: RUF001
    "missing_purchase_budget": "بودجهٔ مصوب برای این دامنه در دسترس نیست",
    "commitment_status_at_calculation": "وضعیت فعلی تعهدات در زمان تهیهٔ گزارش",
}

_DEFAULT_COLUMNS = ("ابتدای بازه", "تغییر در بازه", "پایان بازه")
_COLUMNS = {
    "fixed-assets": ("دفتر دارایی", "اختلاف", "دفتر کل"),
    "item-margins": ("درآمد", "بهای اولیه با علامت کاهنده", "حاشیهٔ سود اولیه"),
}


@dataclass(frozen=True)
class Coverage:
    code: str
    description: str


@dataclass(frozen=True)
class WidgetSource:
    title: str
    kind: Kind
    source_version: str
    columns: tuple[str, str, str]


@dataclass(frozen=True)
class Report:
    kind: Kind
    title: str
    basis: ledger_reports.Basis
    policy_version: str
    source_version: str
    coverage: list[Coverage]
    columns: tuple[str, str, str]
    sections: list[statement_rows.Section]
    widget_sources: tuple[WidgetSource, ...] = ()


@dataclass(frozen=True)
class JournalEvidence:
    journal_id: uuid.UUID
    journal_version: int
    journal_digest: str
    journal_policy_version: str
    journal_number: str | None
    document_date: date
    position: int
    account_id: uuid.UUID
    account_code: str
    account_title: str
    side: str
    amount_irr: str
    opening: bool
    source_id: uuid.UUID | None


def verify_version(report: Report, source_version: str | None) -> None:
    if source_version is not None and report.source_version != source_version:
        raise ConflictError(
            "the report source changed; review its current version", field_name="source_version"
        )


def _section_evidence(section: statement_rows.Section) -> dict:
    evidence = asdict(section)
    for row in evidence["rows"]:
        if row["interval_end_date"] is None:
            del row["interval_end_date"]
    return evidence


def run(
    session: Session,
    access: CompanyAccess,
    kind: Kind,
    filters: ledger_reports.Filters,
    *,
    permission: ledger_reports.ReportPermission = "view",
) -> Report:
    basis = ledger_reports.report_basis(session, access, filters, permission)
    versions: dict[uuid.UUID, tuple[int, str]] = {}
    mappings = []
    if kind in statement_rows.TITLES:
        policy = statement_rows.POLICY
        access.require("reports", "view")
        entries = statement_rows.entries(session, access, basis, statement_only=True)
        for entry in entries:
            versions[entry.journal.id] = (entry.revision.version, entry.revision.digest)
        if kind == "cash-flow":
            sections, limitations, mappings = statement_rows.cash_flow(session, access, entries)
        else:
            sections = statement_rows.financial_rows(cast(statement_rows.Kind, kind), entries)
            limitations = ()
        limitations = ("management_presentation", *limitations)
    else:
        policy = _POLICY
        if permission == "export" and kind == "payroll":
            access.require("payroll", "export")
        sections, limitations = operational.generate(
            session, access, basis, cast(operational.Kind, kind)
        )

    reasons = (*basis.coverage_reasons, *limitations)
    if basis.branch_id is not None and kind in statement_rows.TITLES:
        reasons += ("branch_filter",)
    coverage = [Coverage(code, _COVERAGE.get(code, code)) for code in dict.fromkeys(reasons)]
    columns = _COLUMNS.get(kind, _DEFAULT_COLUMNS)
    source_version = digest(
        {
            "company": access.company_id,
            "kind": kind,
            "policy": policy,
            "basis": {key: value for key, value in asdict(basis).items() if key != "calculated_at"},
            "journals": sorted(versions.items()),
            "mappings": mappings,
            "coverage": [item.code for item in coverage],
            "sections": [_section_evidence(section) for section in sections],
        }
    )
    return Report(kind, TITLES[kind], basis, policy, source_version, coverage, columns, sections)


def account_evidence(
    session: Session,
    access: CompanyAccess,
    kind: statement_rows.Kind,
    filters: ledger_reports.Filters,
    *,
    account_id: uuid.UUID,
    source_version: str,
    offset: int,
    limit: int,
) -> list[JournalEvidence]:
    if kind == "cash-flow":
        raise InvalidInputError("cash flow evidence is available by journal", field_name="kind")
    report = run(session, access, kind, filters)
    verify_version(report, source_version)
    if not any(row.account_id == account_id for section in report.sections for row in section.rows):
        raise NotFoundError("report account not found")
    entries = statement_rows.entries(session, access, report.basis, statement_only=True)
    closing = statement_rows.closing_ids_for(entries) if kind == "profit-and-loss" else set()
    eligible = [
        entry
        for entry in entries
        if entry.line.account_id == account_id
        and (
            kind != "profit-and-loss"
            or (
                not entry.before
                and not entry.revision.is_opening
                and entry.journal.id not in closing
            )
        )
    ]
    return [
        JournalEvidence(
            entry.journal.id,
            entry.revision.version,
            entry.revision.digest,
            entry.revision.policy_version,
            entry.journal.number,
            entry.revision.document_date,
            entry.line.position,
            entry.line.account_id,
            entry.line.account_code,
            entry.line.account_title,
            entry.line.side,
            str(int(entry.line.amount_irr)),
            entry.before,
            entry.journal.source_id,
        )
        for entry in eligible[offset : offset + limit]
    ]


@dataclass(frozen=True)
class ComparisonLine:
    label: str
    current_irr: str | None
    comparison_irr: str | None
    difference_irr: str | None


@dataclass(frozen=True)
class Comparison:
    current: Report
    comparison: Report
    totals: list[ComparisonLine]


def compare(
    session: Session,
    access: CompanyAccess,
    kind: Literal["financial-position", "profit-and-loss", "equity-changes", "cash-flow"],
    first: ledger_reports.Filters,
    second: ledger_reports.Filters,
) -> Comparison:
    reports = [run(session, access, kind, filters) for filters in (first, second)]
    current, previous = reports
    prior_rows = {row.label: row for row in previous.sections[0].rows} if previous.sections else {}
    first_rows = current.sections[0].rows if current.sections else []
    values = []
    for row in first_rows:
        prior = prior_rows.get(row.label)
        use_change = kind == "profit-and-loss" or row.closing_irr is None
        actual = row.change_irr if use_change else row.closing_irr
        prior_value = (
            (prior.change_irr if use_change else prior.closing_irr) if prior is not None else None
        )
        delta = (
            str(int(actual) - int(prior_value))
            if actual is not None
            and prior_value is not None
            and not any("missing_period" in item.basis.coverage_reasons for item in reports)
            else None
        )
        values.append(ComparisonLine(row.label, actual, prior_value, delta))
    return Comparison(current, previous, values)
