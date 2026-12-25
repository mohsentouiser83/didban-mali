"""Financial report rows on the D25 chart, backed by posted journal versions."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from didban.access.service import CompanyAccess
from didban.ledger import ledger_reports
from didban.ledger.fiscal_carryforward import branch_at
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccountRole

Kind = Literal["financial-position", "profit-and-loss", "equity-changes", "cash-flow"]
POLICY = "d25_management_statements_v1"

TITLES: dict[Kind, str] = {
    "financial-position": "صورت وضعیت مالی",
    "profit-and-loss": "صورت سود و زیان",
    "equity-changes": "صورت تغییرات حقوق مالکانه",
    "cash-flow": "صورت جریان وجوه نقد",
}
GROUPS = {
    "1": "دارایی‌های جاری",
    "2": "دارایی‌های غیرجاری",
    "3": "بدهی‌های جاری",
    "4": "بدهی‌های غیرجاری",
    "5": "حقوق مالکانه ثبت‌شده",
    "6": "درآمد‌ها",  # noqa: RUF001
    "7": "بهای تمام‌شده",
    "8": "هزینه‌ها",  # noqa: RUF001
}
CASH_ROLES = ("cash", "bank", "petty_cash")


@dataclass(frozen=True)
class ReportRow:
    label: str
    opening_irr: str | None = None
    change_irr: str | None = None
    closing_irr: str | None = None
    reference: str | None = None
    document_date: date | None = None
    account_id: uuid.UUID | None = None
    source_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    status: str | None = None
    journal_id: uuid.UUID | None = None
    journal_version: int | None = None
    interval_end_date: date | None = None


@dataclass(frozen=True)
class Section:
    label: str
    rows: list[ReportRow]


@dataclass(frozen=True)
class Entry:
    journal: Journal
    revision: JournalVersion
    line: JournalLine
    before: bool

    @property
    def debit(self) -> int:
        return int(self.line.amount_irr) * (1 if self.line.side == "debit" else -1)

    @property
    def branch_id(self) -> uuid.UUID | None:
        return branch_at(self.revision, self.line.position)


@dataclass
class Amounts:
    opening: int = 0
    movement: int = 0
    income: int = 0

    @property
    def closing(self) -> int:
        return self.opening + self.movement


def entries(
    session: Session, access: CompanyAccess, basis: ledger_reports.Basis, *,
    statement_only: bool = False,
) -> list[Entry]:
    query = ledger_reports.period_lines(
        select(Journal, JournalVersion, JournalLine),
        access,
        basis,
        start=basis.first_fiscal_start,
    ).order_by(JournalVersion.document_date, Journal.sequence, Journal.id, JournalLine.position)
    if statement_only:
        # Keep the posted identities and evidence fields, but skip draft payloads,
        # approvals and other large JSON columns on the standard statement path.
        query = query.options(
            load_only(
                Journal.id, Journal.number, Journal.kind, Journal.reverses_id,
                Journal.replaces_id, Journal.payroll_payment_id, Journal.source_id,
                raiseload=True,
            ),
            load_only(
                JournalVersion.document_date, JournalVersion.version, JournalVersion.digest,
                JournalVersion.is_opening, JournalVersion.policy_version, raiseload=True,
            ),
            load_only(
                JournalLine.position, JournalLine.account_id, JournalLine.account_code,
                JournalLine.account_title, JournalLine.amount_irr, JournalLine.side,
                raiseload=True,
            ),
        )
    return [
        Entry(
            journal,
            revision,
            line,
            revision.document_date < basis.start_date
            or (revision.document_date == basis.start_date and revision.is_opening),
        )
        for journal, revision, line in session.execute(query)
    ]


def closing_ids_for(entries: list[Entry]) -> set[uuid.UUID]:
    children: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    closing: set[uuid.UUID] = set()
    for entry in entries:
        journal = entry.journal
        if journal.kind == "closing":
            closing.add(journal.id)
        ancestor = journal.reverses_id or journal.replaces_id
        if ancestor is not None:
            children[ancestor].add(journal.id)
    pending = list(closing)
    while pending:
        for child in children[pending.pop()] - closing:
            closing.add(child)
            pending.append(child)
    return closing


def _balance(label: str, opening: int, movement: int, **evidence) -> ReportRow:
    return ReportRow(label, str(opening), str(movement), str(opening + movement), **evidence)


def _group_rows(
    groups: tuple[str, ...],
    accounts: dict[tuple[uuid.UUID, str, str], Amounts],
    *,
    income: bool = False,
) -> list[ReportRow]:
    rows = []
    for (account_id, code, title), amounts in sorted(accounts.items(), key=lambda item: item[0][1]):
        group = code[0]
        if group not in groups:
            continue
        metadata = {"reference": code, "account_id": account_id}
        if income:
            rows.append(ReportRow(title, change_irr=str(amounts.income), **metadata))
        else:
            sign = 1 if group in "12" else -1
            rows.append(
                _balance(title, sign * amounts.opening, sign * amounts.movement, **metadata)
            )
    return rows


def financial_rows(kind: Kind, entries: list[Entry]) -> list[Section]:
    closing_ids = closing_ids_for(entries)
    accounts: dict[tuple[uuid.UUID, str, str], Amounts] = {}
    groups = {code: Amounts() for code in GROUPS}
    # Display the last posted title while aggregating by stable account identity.
    titles = {entry.line.account_id: entry.line.account_title for entry in entries}
    for entry in entries:
        line = entry.line
        group = line.account_code[0]
        if group not in groups:
            continue
        account = accounts.setdefault(
            (line.account_id, line.account_code, titles[line.account_id]), Amounts()
        )
        for total in (groups[group], account):
            if entry.before:
                total.opening += entry.debit
            else:
                total.movement += entry.debit
                if (
                    group in "678"
                    and not entry.revision.is_opening
                    and entry.journal.id not in closing_ids
                ):
                    total.income -= entry.debit

    def balance(label: str, codes: str, sign: int = 1) -> ReportRow:
        return _balance(
            label,
            sign * sum(groups[code].opening for code in codes),
            sign * sum(groups[code].movement for code in codes),
        )

    profit = sum(groups[code].income for code in "678")
    if kind == "profit-and-loss":
        summary = [
            ReportRow("درآمد‌ها", change_irr=str(groups["6"].income)),  # noqa: RUF001
            ReportRow("بهای تمام‌شده", change_irr=str(groups["7"].income)),
            ReportRow("سود (زیان) ناخالص", change_irr=str(groups["6"].income + groups["7"].income)),
            ReportRow("هزینه‌ها", change_irr=str(groups["8"].income)),  # noqa: RUF001
            ReportRow("سود (زیان) دوره", change_irr=str(profit)),
        ]
        return [
            Section("خلاصه", summary),
            Section("ریز حساب‌های سود و زیان", _group_rows(tuple("678"), accounts, income=True)),
        ]
    equity = balance("جمع حقوق مالکانه", "5678", -1)
    pending = balance("سود (زیان) منتقل‌نشده", "678", -1)
    summary = [balance(GROUPS["5"], "5", -1), pending, equity]
    if kind == "equity-changes":
        movement = -sum(groups[code].movement for code in "5678")
        summary += [
            ReportRow("سود (زیان) دوره", change_irr=str(profit)),
            ReportRow("سایر تغییرات خالص", change_irr=str(movement - profit)),
        ]
        return [
            Section("خلاصه", summary),
            Section("اجزای حقوق مالکانه", _group_rows(("5",), accounts)),
        ]

    sections = [balance(GROUPS[code], code, 1 if code in "12" else -1) for code in "1234"]
    assets = balance("جمع دارایی‌ها", "12")  # noqa: RUF001
    claims = balance("جمع بدهی‌ها و حقوق مالکانه", "345678", -1)  # noqa: RUF001
    return [
        Section(
            "خلاصه",
            [
                *sections[:2],
                assets,
                *sections[2:],
                balance("جمع بدهی‌ها", "34", -1),  # noqa: RUF001
                *summary,
                claims,
            ],
        ),
        *[Section(GROUPS[code], _group_rows((code,), accounts)) for code in "12345"],
        Section("ریز نتیجهٔ منتقل‌نشده", _group_rows(tuple("678"), accounts)),
    ]


def _cash_class(journal: Journal, counterpart_roles: set[str | None]) -> str:
    if journal.payroll_payment_id is not None:
        return "operating"
    # Classify only when every counterpart is a recognized principal account.
    if counterpart_roles and counterpart_roles <= {"short_term_loan", "long_term_loan", "capital"}:
        return "financing"
    if counterpart_roles and counterpart_roles <= {
        "long_term_investment",
        "asset_under_construction",
    }:
        return "investing"
    if counterpart_roles and counterpart_roles <= {
        "receivable_trade",
        "payable_trade",
        "customer_advance",
        "supplier_advance",
        "sales_revenue",
        "service_revenue",
        "payroll_payable",
        "insurance_payable",
        "payroll_tax_payable",
        "input_vat",
        "output_vat",
    }:
        return "operating"
    return "unclassified"


def cash_flow(
    session: Session,
    access: CompanyAccess,
    entries: list[Entry],
) -> tuple[list[Section], tuple[str, ...], list[tuple[str, uuid.UUID, int]]]:
    mappings = list(
        session.execute(
            select(ChartAccountRole.role, ChartAccountRole.account_id, ChartAccountRole.version)
            .where(ChartAccountRole.company_id == access.company_id)
            .order_by(ChartAccountRole.role)
        ).tuples()
    )
    roles = {role: account for role, account, _ in mappings}
    cash_accounts = {roles[role] for role in CASH_ROLES if role in roles}
    if not {"cash", "bank"} <= roles.keys():
        return [], ("missing_cash_mapping",), mappings
    by_account: dict[uuid.UUID, set[str]] = defaultdict(set)
    for role, account, _version in mappings:
        by_account[account].add(role)

    labels = {
        "operating": "فعالیت‌های عملیاتی",
        "investing": "فعالیت‌های سرمایه‌گذاری",
        "financing": "فعالیت‌های تأمین مالی",
        "unclassified": "گردش‌های طبقه‌بندی‌نشده",
    }
    by_journal: dict[uuid.UUID, list[Entry]] = defaultdict(list)
    for entry in entries:
        by_journal[entry.journal.id].append(entry)
    opening = 0
    coverage = ["cash_equivalents_unverified"]
    parts: dict[str, list[ReportRow]] = {key: [] for key in labels}
    totals: dict[str, int] = dict.fromkeys(labels, 0)
    for journal_entries in by_journal.values():
        first = journal_entries[0]
        amount = sum(
            entry.debit for entry in journal_entries if entry.line.account_id in cash_accounts
        )
        if first.before:
            opening += amount
            continue
        if not amount:
            continue
        counterparts = {
            next(iter(account_roles))
            if len(account_roles := by_account[entry.line.account_id]) == 1
            else None
            for entry in journal_entries
            if entry.line.account_id not in cash_accounts
            and not entry.line.account_code.startswith("9")
        }
        key = _cash_class(first.journal, counterparts)
        totals[key] += amount
        parts[key].append(
            ReportRow(
                labels[key],
                change_irr=str(amount),
                reference=first.journal.number,
                document_date=first.revision.document_date,
                journal_id=first.journal.id,
                journal_version=first.revision.version,
            )
        )
    if parts["unclassified"]:
        coverage.append("unclassified_cash_flows")
    summary = [ReportRow(label, change_irr=str(totals[key])) for key, label in labels.items()]
    summary.append(_balance("موجودی حساب‌های نقدی دارای نگاشت", opening, sum(totals.values())))
    return (
        [
            Section("خلاصه", summary),
            *(Section(labels[key], rows) for key, rows in parts.items() if rows),
        ],
        tuple(coverage),
        mappings,
    )
