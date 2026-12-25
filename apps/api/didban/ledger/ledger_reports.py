"""Posted ledger reads with independent date and current permission scopes."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from typing import Literal

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import service as company_settings
from didban.company.fiscal import fiscal_year_of
from didban.errors import InvalidInputError, NotFoundError
from didban.ledger.fiscal_carryforward import branch_at, is_carried_opening, line_branch
from didban.ledger.journal_inputs import POLICY_VERSION, money
from didban.ledger.journal_references import require_branch
from didban.ledger.journals import allowed_revisions, current_revision_join
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import Branch, ChartAccount, FiscalPeriod

Dimension = Literal["branch", "project", "cost_center", "sales_channel"]
ReportPermission = Literal["view", "export"]
CoverageReason = Literal["branch_scope", "confidential_scope", "missing_period"]


@dataclass(frozen=True)
class Filters:
    fiscal_year: int | None
    start_date: date | None
    end_date: date | None
    branch_id: uuid.UUID | None


@dataclass(frozen=True)
class Basis:
    fiscal_year: int | None
    start_date: date
    end_date: date
    first_fiscal_start: date
    display_unit: str
    settings_version: int
    calculated_at: datetime
    coverage_limited: bool
    coverage_reasons: tuple[CoverageReason, ...]
    branch_id: uuid.UUID | None
    policy_version: str = POLICY_VERSION


@dataclass(frozen=True)
class LedgerResult[Row]:
    basis: Basis
    rows: list[Row]


@dataclass(frozen=True)
class TrialRow:
    account_id: uuid.UUID
    account_code: str
    account_title: str
    normal_balance: str
    is_memorandum: bool
    opening_debit_irr: str
    opening_credit_irr: str
    debit_irr: str
    credit_irr: str
    closing_debit_irr: str
    closing_credit_irr: str


@dataclass(frozen=True)
class ActivityRow:
    journal_id: uuid.UUID
    number: str
    document_date: date
    kind: str
    branch_id: uuid.UUID | None
    position: int
    account_id: uuid.UUID
    account_code: str
    account_title: str
    side: str
    amount_irr: str
    detail1_id: uuid.UUID | None
    detail2_id: uuid.UUID | None
    project_id: uuid.UUID | None
    cost_center_id: uuid.UUID | None
    sales_channel_id: uuid.UUID | None
    description: str
    source_id: uuid.UUID | None
    template_origin_id: uuid.UUID | None
    reverses_id: uuid.UUID | None
    replaces_id: uuid.UUID | None


@dataclass(frozen=True)
class DimensionRow:
    dimension_id: uuid.UUID | None
    dimension_label: str | None
    debit_irr: str
    credit_irr: str


def _fiscal_range_is_configured(
    session: Session,
    company_id: uuid.UUID,
    start: date,
    end: date,
) -> bool:
    periods = session.execute(
        select(FiscalPeriod.start_date, FiscalPeriod.end_date)
        .where(
            FiscalPeriod.company_id == company_id,
            FiscalPeriod.start_date <= end,
            FiscalPeriod.end_date >= start,
        )
        .order_by(FiscalPeriod.start_date)
    )
    next_day = start
    for period_start, period_end in periods:
        if period_start > next_day:
            break
        if period_end >= end:
            return True
        next_day = max(next_day, period_end + timedelta(days=1))
    return False


def report_basis(
    session: Session,
    access: CompanyAccess,
    filters: Filters,
    permission: ReportPermission,
) -> Basis:
    access.require("reports", permission)
    year, start, end = filters.fiscal_year, filters.start_date, filters.end_date
    if start is None and end is None and year is not None:
        period = session.get(FiscalPeriod, (access.company_id, year))
        if period is None:
            raise NotFoundError("fiscal period not found")
        start, end = period.start_date, period.end_date
    if start is None or end is None or end < start:
        raise InvalidInputError("provide an inclusive date range", field_name="start_date")
    if filters.branch_id is not None:
        require_branch(session, access, filters.branch_id, allow_inactive=True)
    settings = company_settings.ensure_settings(session, access)
    try:
        start_year = fiscal_year_of(start, settings.fiscal_year_start_month)
        end_year = fiscal_year_of(end, settings.fiscal_year_start_month)
    except ValueError as exc:
        raise InvalidInputError("unsupported report dates", field_name="start_date") from exc
    coverage_reasons: list[CoverageReason] = []
    if access.branch_scope != "all":
        coverage_reasons.append("branch_scope")
    if not access.can("payroll", "view"):
        coverage_reasons.append("confidential_scope")
    if not _fiscal_range_is_configured(session, access.company_id, start, end):
        coverage_reasons.append("missing_period")
    return Basis(
        fiscal_year=start_year.name if start_year.name == end_year.name else None,
        start_date=start,
        end_date=end,
        first_fiscal_start=start_year.start,
        display_unit=settings.display_unit,
        settings_version=settings.version,
        calculated_at=datetime.now(UTC),
        coverage_limited=bool(coverage_reasons),
        coverage_reasons=tuple(coverage_reasons),
        branch_id=filters.branch_id,
    )


def posted_lines_query(
    query: Select, access: CompanyAccess, through_date: date, *,
    include_carried_openings: bool = False,
) -> Select:
    """Apply the ledger's current posted revision and visibility scope."""
    result = (
        query.select_from(JournalLine)
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == JournalLine.company_id,
                JournalVersion.journal_id == JournalLine.journal_id,
                JournalVersion.version == JournalLine.version,
            ),
        )
        .join(Journal, current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            JournalLine.is_replacement.is_(False),
            JournalVersion.document_date <= through_date,
            *allowed_revisions(access, lines=True),
        )
    )
    return result if include_carried_openings else result.where(~is_carried_opening())


def period_lines(query: Select, access: CompanyAccess, basis: Basis, *, start: date) -> Select:
    result = posted_lines_query(query, access, basis.end_date, include_carried_openings=True).where(
        JournalVersion.document_date >= start,
        ~is_carried_opening() | (JournalVersion.document_date == basis.first_fiscal_start),
    )
    if basis.branch_id is not None:
        result = result.where(line_branch() == basis.branch_id)
    return result


def _sum(side: Literal["debit", "credit"], condition=None):
    side_test = JournalLine.side == side
    if condition is not None:
        side_test = and_(side_test, condition)
    return func.sum(case((side_test, JournalLine.amount_irr), else_=0))


def trial_balance(
    session: Session,
    access: CompanyAccess,
    filters: Filters,
    *,
    permission: ReportPermission = "view",
    account_id: uuid.UUID | None = None,
    detail_id: uuid.UUID | None = None,
) -> LedgerResult[TrialRow]:
    basis = report_basis(session, access, filters, permission)
    opening = or_(
        JournalVersion.document_date < basis.start_date,
        and_(JournalVersion.document_date == basis.start_date, JournalVersion.is_opening.is_(True)),
    )
    query = (
        period_lines(
            select(
                ChartAccount.id,
                ChartAccount.code,
                ChartAccount.title,
                ChartAccount.normal_balance,
                _sum("debit", opening),
                _sum("credit", opening),
                _sum("debit", ~opening),
                _sum("credit", ~opening),
            ),
            access,
            basis,
            start=basis.first_fiscal_start,
        )
        .join(
            ChartAccount,
            and_(
                ChartAccount.company_id == JournalLine.company_id,
                ChartAccount.id == JournalLine.account_id,
            ),
        )
        .group_by(
            ChartAccount.id,
            ChartAccount.code,
            ChartAccount.title,
            ChartAccount.normal_balance,
        )
        .order_by(ChartAccount.code)
    )
    if account_id is not None:
        query = query.where(JournalLine.account_id == account_id)
    if detail_id is not None:
        query = query.where(
            or_(JournalLine.detail1_id == detail_id, JournalLine.detail2_id == detail_id)
        )
    rows = []
    with localcontext() as context:
        context.prec = 65
        for (
            row_account_id,
            code,
            title,
            normal_balance,
            before_dr,
            before_cr,
            debit,
            credit,
        ) in session.execute(query):
            opening_balance = before_dr - before_cr
            closing_balance = opening_balance + debit - credit
            rows.append(
                TrialRow(
                    account_id=row_account_id,
                    account_code=code,
                    account_title=title,
                    normal_balance=normal_balance or "either",
                    is_memorandum=code.startswith("9"),
                    opening_debit_irr=money(max(opening_balance, Decimal(0))),
                    opening_credit_irr=money(max(-opening_balance, Decimal(0))),
                    debit_irr=money(debit),
                    credit_irr=money(credit),
                    closing_debit_irr=money(max(closing_balance, Decimal(0))),
                    closing_credit_irr=money(max(-closing_balance, Decimal(0))),
                )
            )
    return LedgerResult(basis, rows)


def activity(
    session: Session,
    access: CompanyAccess,
    filters: Filters,
    *,
    account_id: uuid.UUID | None,
    offset: int,
    limit: int | None,
    permission: ReportPermission = "view",
    detail_id: uuid.UUID | None = None,
) -> LedgerResult[ActivityRow]:
    basis = report_basis(session, access, filters, permission)
    query = period_lines(
        select(Journal, JournalVersion, JournalLine),
        access,
        basis,
        start=basis.start_date,
    ).order_by(JournalVersion.document_date, Journal.sequence, Journal.id, JournalLine.position)
    if account_id is not None:
        account = session.get(ChartAccount, account_id)
        if account is None or account.company_id != access.company_id:
            raise NotFoundError("account not found")
        if account.level == "subsidiary":
            query = query.where(JournalLine.account_id == account.id)
        else:
            parent_ids = select(ChartAccount.id).where(
                ChartAccount.company_id == access.company_id, ChartAccount.parent_id == account.id
            )
            if account.level == "group":
                parent_ids = select(ChartAccount.id).where(
                    ChartAccount.company_id == access.company_id,
                    ChartAccount.parent_id.in_(parent_ids),
                )
            query = query.where(JournalLine.account_id.in_(parent_ids))
    if detail_id is not None:
        query = query.where(
            or_(JournalLine.detail1_id == detail_id, JournalLine.detail2_id == detail_id)
        )
    result = session.execute(query.offset(offset).limit(limit))
    return LedgerResult(
        basis,
        [
            ActivityRow(
                journal_id=journal.id,
                number=journal.number,
                document_date=version.document_date,
                kind=journal.kind,
                branch_id=branch_at(version, line.position),
                position=line.position,
                account_id=line.account_id,
                account_code=line.account_code,
                account_title=line.account_title,
                side=line.side,
                amount_irr=money(line.amount_irr),
                detail1_id=line.detail1_id,
                detail2_id=line.detail2_id,
                project_id=line.project_id,
                cost_center_id=line.cost_center_id,
                sales_channel_id=line.sales_channel_id,
                description=line.description or version.description,
                source_id=journal.source_id,
                template_origin_id=journal.template_origin_id,
                reverses_id=journal.reverses_id,
                replaces_id=journal.replaces_id,
            )
            for journal, version, line in result
        ],
    )


def dimension_balances(
    session: Session,
    access: CompanyAccess,
    filters: Filters,
    *,
    dimension: Dimension,
    permission: ReportPermission = "view",
) -> LedgerResult[DimensionRow]:
    basis = report_basis(session, access, filters, permission)
    if dimension == "branch":
        model = Branch
        reference_id, label = line_branch(), Branch.name
        join = and_(Branch.company_id == JournalVersion.company_id, Branch.id == reference_id)
    else:
        model = MasterDataRecord
        reference_id = {
            "project": JournalLine.project_id,
            "cost_center": JournalLine.cost_center_id,
            "sales_channel": JournalLine.sales_channel_id,
        }[dimension]
        label = MasterDataRecord.name
        join = and_(
            MasterDataRecord.company_id == JournalLine.company_id,
            MasterDataRecord.id == reference_id,
        )
    query = period_lines(
        select(reference_id, label, _sum("debit"), _sum("credit")),
        access,
        basis,
        start=basis.start_date,
    ).outerjoin(model, join)
    query = query.group_by(reference_id, label).order_by(reference_id.asc().nulls_last())
    return LedgerResult(
        basis,
        [
            DimensionRow(identity, name, money(debit), money(credit))
            for identity, name, debit, credit in session.execute(query)
        ],
    )
