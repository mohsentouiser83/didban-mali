"""Capture year-end report snapshots with exact journal and approval lineage."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import and_, func, insert, select
from sqlalchemy.engine import TupleResult
from sqlalchemy.orm import Session, defer

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, NotFoundError
from didban.fixed_assets import impairment_basis
from didban.ledger import chart, close_statements, fiscal_carryforward, fiscal_close_cases, journals
from didban.ledger.journal_inputs import digest, required_text
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import (
    ChartAccount,
    FiscalMonth,
    FiscalMonthEvent,
    FiscalPeriod,
    FiscalPeriodEvent,
)
from didban.persistence.period_close_package_models import (
    PeriodClosePackage,
    PeriodClosePackageApproval,
    PeriodClosePackageJournal,
)
from didban.trade.orders import lock_current_membership

PackageRecord = tuple[PeriodClosePackage, PeriodClosePackageApproval | None]
Category = Literal["opening", "closing", "adjustment", "activity"]
_MONTHS_PER_YEAR = 12


@dataclass(frozen=True, slots=True)
class Evidence:
    journal: Journal
    revision: JournalVersion
    category: Category


def _access(
    access: CompanyAccess, permission: Literal["view", "create", "approve"] = "view"
) -> None:
    fiscal_carryforward.require_access(access)
    access.require("journals", "view")
    access.require("reconciliation", "view")
    access.require("close_packages", "view")
    access.require("close_packages", permission)


def _locked_period(session: Session, access: CompanyAccess, year: int) -> FiscalPeriod:
    # Period writes and case changes take the same fiscal lock. Keeping this
    # row exclusive gives the package a single closed balance and case basis.
    period = session.get(
        FiscalPeriod,
        (access.company_id, year),
        with_for_update=True,
        populate_existing=True,
    )
    if period is None:
        raise NotFoundError("fiscal period not found")
    return period


def _manifest(session: Session, access: CompanyAccess, year: int) -> tuple[Evidence, ...]:
    rows = (
        session.execute(
            select(Journal, JournalVersion)
            .join(JournalVersion, journals.current_revision_join())
            .where(
                Journal.company_id == access.company_id,
                Journal.posted_at.is_not(None),
                JournalVersion.fiscal_year == year,
                *journals.allowed_revisions(access),
            )
            .order_by(JournalVersion.document_date, Journal.id)
        )
        .tuples()
        .all()
    )
    children: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    closing = {row.id for row, _ in rows if row.kind == "closing"}
    for journal, _ in rows:
        ancestor = journal.reverses_id or journal.replaces_id
        if ancestor is not None:
            children[ancestor].append(journal.id)
    # Corrections of this year's closing entries remain in the closing category.
    pending = list(closing)
    while pending:
        for child in children[pending.pop()]:
            if child not in closing:
                closing.add(child)
                pending.append(child)
    return tuple(
        Evidence(row, revision, _category(row, revision, closing)) for row, revision in rows
    )


def _category(journal: Journal, revision: JournalVersion, closing_ids: set[uuid.UUID]) -> Category:
    if revision.is_opening:
        return "opening"
    if journal.id in closing_ids:
        return "closing"
    if (
        journal.reverses_id is not None
        or journal.replaces_id is not None
        or journal.stocktake_id is not None
        or journal.purchase_cost_id is not None
        or journal.fixed_asset_depreciation_id is not None
        or journal.fixed_asset_retirement_id is not None
        or impairment_basis.managed(revision.operation)
        or (revision.operation or {}).get("workflow") == "period_adjustment"
    ):
        return "adjustment"
    return "activity"


def _locks(session: Session, period: FiscalPeriod) -> dict:
    annual = session.get(FiscalPeriodEvent, (period.company_id, period.fiscal_year, period.version))
    month, event = FiscalMonth, FiscalMonthEvent
    latest_month_locks = session.scalars(
        select(event)
        .join(
            month,
            and_(
                month.company_id == event.company_id,
                month.fiscal_year == event.fiscal_year,
                month.month == event.month,
                month.version == event.version,
            ),
        )
        .where(
            event.company_id == period.company_id,
            event.fiscal_year == period.fiscal_year,
            month.is_closed.is_(True),
        )
        .order_by(event.month)
    ).all()
    if annual is None or annual.action != "closed" or len(latest_month_locks) != _MONTHS_PER_YEAR:
        raise ConflictError("the fiscal close lock evidence is incomplete")
    return {
        "annual": {
            "version": annual.version,
            "reason": annual.reason,
            "actor_id": str(annual.actor_id),
            "recorded_at": annual.created_at.isoformat(),
        },
        "months": [
            {
                "month": item.month,
                "version": item.version,
                "reason": item.reason,
                "actor_id": str(item.actor_id),
                "recorded_at": item.created_at.isoformat(),
            }
            for item in latest_month_locks
        ],
    }


def _journal_reference(journal: Journal, revision: JournalVersion) -> dict:
    return {
        "journal_id": str(journal.id),
        "version": revision.version,
        "digest": revision.digest,
        "document_date": revision.document_date.isoformat(),
        "number": journal.number,
        "posted_at": journal.posted_at.isoformat() if journal.posted_at else None,
        "posted_by": str(journal.posted_by) if journal.posted_by else None,
        "approval": journal.approval,
    }


def _close_evidence(
    session: Session,
    access: CompanyAccess,
    year: int,
    evidence: tuple[Evidence, ...],
) -> dict | None:
    carry = fiscal_carryforward.active_close(session, access.company_id, year)
    if carry is None:
        return None
    closing = next(item for item in evidence if item.journal.id == carry.closing_journal_id)
    opening = (
        journals.journal_detail(session, access, carry.opening_journal_id)
        if carry.opening_journal_id
        else None
    )
    operation = closing.revision.operation or {}
    return {
        "closing": _journal_reference(closing.journal, closing.revision),
        "reconciliation": operation["reconciliation"],
        "source_basis_digest": operation["source_basis_digest"],
        "opening": _journal_reference(opening.journal, opening.revision) if opening else None,
        "target_year": carry.target_year,
        **({"foreign_currency_basis": operation["foreign_currency_basis"]}
           if "foreign_currency_basis" in operation else {}),
    }


def _comparative(session: Session, company_id: uuid.UUID, year: int) -> dict | None:
    package, approval = PeriodClosePackage, PeriodClosePackageApproval
    previous = session.scalar(
        select(package)
        .join(
            approval,
            and_(
                approval.company_id == package.company_id,
                approval.fiscal_year == package.fiscal_year,
                approval.package_version == package.version,
            ),
        )
        .where(package.company_id == company_id, package.fiscal_year == year - 1)
        .order_by(package.version.desc())
        .limit(1)
    )
    if previous is None:
        return None
    statements = previous.snapshot["statements"]
    return {
        "fiscal_year": previous.fiscal_year,
        "version": previous.version,
        "digest": previous.digest,
        "financial_position": statements["financial_position"]["closing"],
        "profit_or_loss_irr": statements["profit_and_loss"]["profit_or_loss_irr"],
    }


def _discrepancies(session: Session, access: CompanyAccess, year: int) -> list[dict]:
    return [
        {
            "case_id": str(case.id),
            "control": case.control,
            "version": event.version,
            "evidence_key": case.evidence_key,
            "description": case.description,
            "owner_membership_id": str(event.owner_membership_id),
            "status": event.status,
            "note": event.note,
            "actor_id": str(event.actor_id),
            "recorded_at": event.created_at.isoformat(),
        }
        for case, event in fiscal_close_cases.case_snapshot(session, access, year)
    ]


def _snapshot(
    session: Session,
    access: CompanyAccess,
    period: FiscalPeriod,
    evidence: tuple[Evidence, ...],
) -> dict:
    year = period.fiscal_year
    source_chart = chart.lock_chart(session, access.company_id, for_posting=True)
    closing_ids = {row.journal.id for row in evidence if row.category == "closing"}
    recorded_close = _close_evidence(session, access, year, evidence)
    comparative = _comparative(session, access.company_id, year)
    limits = ["unclassified_cash_flows", "no_statutory_statement_disclosures"]
    if comparative is None:
        limits.append("approved_comparative_package_unavailable")
    if recorded_close is None:
        limits.append("managed_reconciliation_evidence_unavailable")
    reversed_ids = {row.journal.reverses_id for row in evidence if row.journal.reverses_id}
    if not any(
        item.category == "opening"
        and item.journal.kind != "reversal"
        and item.journal.id not in reversed_ids
        for item in evidence
    ):
        prior = session.get(FiscalPeriod, (access.company_id, year - 1))
        if prior is not None:
            limits.append("opening_journal_unavailable")
    categories = ("opening", "closing", "adjustment", "activity")
    counts = dict.fromkeys(categories, 0)
    for row in evidence:
        counts[row.category] += 1
    return {
        "scope": "company",
        "start_date": period.start_date.isoformat(),
        "end_date": period.end_date.isoformat(),
        "coverage_limits": limits,
        "chart_template": {
            "code": source_chart.template_code,
            "version": source_chart.template_version,
        }
        if source_chart
        else None,
        "general_account_titles": dict(session.execute(
            select(ChartAccount.code, ChartAccount.title).where(
                ChartAccount.company_id == access.company_id, ChartAccount.level == "general",
            ).order_by(ChartAccount.code)
        ).tuples().all()),
        "closing_locks": _locks(session, period),
        "close_evidence": recorded_close,
        "discrepancies": _discrepancies(session, access, year),
        "statements": close_statements.generate(session, access, period, closing_ids),
        "comparative": comparative,
        "source_counts": counts,
        "journal_manifest_digest": digest(
            [
                (row.journal.id, row.revision.version, row.revision.digest, row.category)
                for row in evidence
            ]
        ),
    }


def _approval(session: Session, package: PeriodClosePackage) -> PeriodClosePackageApproval | None:
    return session.get(
        PeriodClosePackageApproval,
        (package.company_id, package.fiscal_year, package.version),
    )


def create(
    session: Session,
    access: CompanyAccess,
    year: int,
    *,
    period_version: int,
    request_key: str,
) -> PackageRecord:
    access = lock_current_membership(session, access)
    _access(access, "create")
    period = _locked_period(session, access, year)
    key = required_text(request_key, "request_key", maximum=120)
    package = PeriodClosePackage
    by_year = select(package).where(
        package.company_id == access.company_id, package.fiscal_year == year
    )
    existing = session.scalar(by_year.where(package.request_key == key))
    if existing is not None:
        if existing.created_by != access.actor.user_id or existing.period_version != period_version:
            raise ConflictError("the close package request key is in use", field_name="request_key")
        return existing, _approval(session, existing)
    if period.version != period_version or not period.is_closed:
        raise ConflictError(
            "select the current closed fiscal period version", field_name="period_version"
        )

    latest = session.scalar(by_year.with_only_columns(func.max(package.version))) or 0
    evidence = _manifest(session, access, year)
    snapshot = _snapshot(session, access, period, evidence)
    version = latest + 1
    checksum = digest((access.company_id, year, period.version, version, snapshot))
    created = package(
        company_id=access.company_id,
        fiscal_year=year,
        version=version,
        period_version=period.version,
        request_key=key,
        digest=checksum,
        snapshot=snapshot,
        created_by=access.actor.user_id,
    )
    session.add(created)
    session.flush()
    if evidence:
        session.execute(
            insert(PeriodClosePackageJournal),
            [
                {
                    "company_id": access.company_id,
                    "fiscal_year": year,
                    "package_version": version,
                    "journal_id": item.journal.id,
                    "journal_version": item.revision.version,
                    "category": item.category,
                }
                for item in evidence
            ],
        )
    record_audit(
        session,
        access,
        event="period_close_package.created",
        detail={
            "fiscal_year": year,
            "version": version,
            "period_version": period.version,
            "digest": checksum,
        },
    )
    return created, None


def get(session: Session, access: CompanyAccess, year: int, version: int) -> PackageRecord:
    _access(access)
    package = session.get(PeriodClosePackage, (access.company_id, year, version))
    if package is None:
        raise NotFoundError("period close package version not found")
    return package, _approval(session, package)


def approve(
    session: Session,
    access: CompanyAccess,
    year: int,
    version: int,
    approved_digest: str,
) -> PackageRecord:
    access = lock_current_membership(session, access)
    _access(access, "approve")
    period = _locked_period(session, access, year)
    package, saved = get(session, access, year, version)
    if package.digest != approved_digest:
        raise ConflictError("the close package digest changed", field_name="digest")
    if saved is not None:
        return package, saved
    if not period.is_closed or period.version != package.period_version:
        raise ConflictError(
            "generate a package for the new fiscal lock version before approval",
            field_name="version",
        )

    provenance = access.permission_provenance.get(
        ("reports", "approve"), {"source": "access_profile"},
    )
    approval = PeriodClosePackageApproval(
        company_id=access.company_id,
        fiscal_year=year,
        package_version=version,
        approved_digest=approved_digest,
        approved_by=access.actor.user_id,
        membership_id=access.membership_id,
        role=None,
        permission_source=provenance["source"],
    )
    session.add(approval)
    record_audit(
        session,
        access,
        event="period_close_package.approved",
        detail={
            "fiscal_year": year,
            "version": version,
            "digest": approved_digest,
            "permission_source": approval.permission_source,
            "permission_provenance": provenance,
            "membership_id": str(access.membership_id),
        },
    )
    session.flush()
    return package, approval


def packages(
    session: Session,
    access: CompanyAccess,
    year: int,
    *,
    offset: int,
    limit: int,
) -> list[PackageRecord]:
    _access(access)
    fiscal_carryforward.period_for_year(session, access.company_id, year)
    package, approval = PeriodClosePackage, PeriodClosePackageApproval
    return list(
        session.execute(
            select(package, approval)
            .options(defer(package.snapshot))
            .outerjoin(
                approval,
                and_(
                    approval.company_id == package.company_id,
                    approval.fiscal_year == package.fiscal_year,
                    approval.package_version == package.version,
                ),
            )
            .where(package.company_id == access.company_id, package.fiscal_year == year)
            .order_by(package.version.desc())
            .offset(offset)
            .limit(limit)
        ).tuples()
    )


def _evidence_query(company_id: uuid.UUID, year: int, version: int):
    row = PeriodClosePackageJournal
    return (
        select(Journal, JournalVersion, row.category)
        .select_from(row)
        .join(Journal, and_(Journal.company_id == row.company_id, Journal.id == row.journal_id))
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == row.company_id,
                JournalVersion.journal_id == row.journal_id,
                JournalVersion.version == row.journal_version,
            ),
        )
        .where(
            row.company_id == company_id, row.fiscal_year == year, row.package_version == version
        )
    )


def _require_evidence_access(
    session: Session,
    access: CompanyAccess,
    year: int,
    version: int,
) -> None:
    _access(access)
    package = PeriodClosePackage
    if (
        session.scalar(
            select(package.version).where(
                package.company_id == access.company_id,
                package.fiscal_year == year,
                package.version == version,
            )
        )
        is None
    ):
        raise NotFoundError("period close package version not found")


@contextmanager
def approved_book_rows(
    session: Session, access: CompanyAccess, year: int, version: int,
) -> Iterator[
    tuple[PeriodClosePackage, TupleResult[tuple[Journal, JournalVersion, str, JournalLine]]]
]:
    access.require("tax", "export")
    access.require("journals", "export")
    package, approval = get(session, access, year, version)
    if approval is None:
        raise ConflictError("approve the close package before exporting the commercial books basis")
    evidence = _evidence_query(access.company_id, year, version)
    if not access.can("payroll", "export") and session.scalar(
        select(evidence.where(JournalVersion.is_confidential.is_(True)).exists())
    ):
        access.require("payroll", "export")
    line = JournalLine
    query = (
        evidence.add_columns(line)
        .join(line, and_(
            line.company_id == JournalVersion.company_id,
            line.journal_id == JournalVersion.journal_id,
            line.version == JournalVersion.version,
            line.is_replacement.is_(False),
        ))
        .order_by(JournalVersion.document_date, Journal.sequence, Journal.id, line.position)
        .execution_options(yield_per=500)
    )
    with session.execute(query) as result:
        yield package, result.tuples()


def evidence_list(
    session: Session,
    access: CompanyAccess,
    year: int,
    version: int,
    *,
    category: Category | None,
    account_id: uuid.UUID | None,
    offset: int,
    limit: int,
) -> list[Evidence]:
    _require_evidence_access(session, access, year, version)
    query = _evidence_query(access.company_id, year, version)
    if category is not None:
        query = query.where(PeriodClosePackageJournal.category == category)
    if account_id is not None:
        line = JournalLine
        query = query.where(
            select(line.position)
            .where(
                line.company_id == JournalVersion.company_id,
                line.journal_id == JournalVersion.journal_id,
                line.version == JournalVersion.version,
                line.is_replacement.is_(False),
                line.account_id == account_id,
            )
            .exists()
        )
    return [
        Evidence(*row)
        for row in session.execute(
            query.order_by(JournalVersion.document_date, Journal.id).offset(offset).limit(limit)
        )
    ]


def evidence_detail(
    session: Session,
    access: CompanyAccess,
    year: int,
    version: int,
    journal_id: uuid.UUID,
) -> tuple[Evidence, list[JournalLine]]:
    _require_evidence_access(session, access, year, version)
    match = session.execute(
        _evidence_query(access.company_id, year, version).where(Journal.id == journal_id)
    ).one_or_none()
    if match is None:
        raise NotFoundError("journal is outside this close package")
    row = Evidence(*match)
    line = JournalLine
    lines = list(
        session.scalars(
            select(line)
            .where(
                line.company_id == access.company_id,
                line.journal_id == row.journal.id,
                line.version == row.revision.version,
                line.is_replacement.is_(False),
            )
            .order_by(line.position)
        )
    )
    return row, lines
