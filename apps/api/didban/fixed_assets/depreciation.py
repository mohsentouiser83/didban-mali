"""Book depreciation posted through the financial journal workflow."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import Numeric, and_, cast, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.fixed_assets import impairment_basis, production, register, schedule
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, money
from didban.ledger.journal_references import get_accounts
from didban.persistence.fixed_asset_models import (
    FixedAsset,
    FixedAssetDepreciation,
    FixedAssetImpairment,
    FixedAssetService,
)
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import FiscalMonth
from didban.trade.orders import lock_current_membership


@dataclass(frozen=True)
class Quote:
    asset_id: uuid.UUID
    fiscal_year: int
    month: int
    period_start: date
    period_end: date
    in_service_on: date
    basis_start: date
    method: str
    useful_days: int | None
    cost_irr: str
    residual_irr: str
    opening_accumulated_irr: str
    prior_accumulated_irr: str
    depreciation_irr: str
    ending_accumulated_irr: str
    ending_carrying_irr: str
    earlier_charge_in_period_irr: str = "0"
    impairment_irr: str = "0"
    expected_units: str | None = None
    period_units: str | None = None
    production_version: int | None = None
    production_evidence: str | None = None


@dataclass(frozen=True)
class DepreciationRecord:
    depreciation_id: uuid.UUID
    quote: Quote
    journal: journals.JournalRecord


def _period(session: Session, access: CompanyAccess, year: int, month: int) -> FiscalMonth:
    period = session.get(FiscalMonth, (access.company_id, year, month))
    if period is None:
        raise NotFoundError("fiscal month not found")
    return period


def posted_amount_query():
    """Depreciation amounts from the exact posted operational revision."""
    document = FixedAssetDepreciation
    monthly = (
        select(
            document.company_id,
            document.asset_id,
            JournalVersion.document_date,
            cast(JournalVersion.operation["quote"]["depreciation_irr"].as_string(), Numeric).label(
                "amount"
            ),
        )
        .join(
            Journal,
            and_(
                Journal.company_id == document.company_id,
                Journal.fixed_asset_depreciation_id == document.id,
            ),
        )
        .join(JournalVersion, journals.current_revision_join())
        .where(Journal.posted_at.is_not(None))
    )
    impairment = FixedAssetImpairment
    return monthly.union_all(select(
        impairment.company_id, impairment.asset_id, impairment.effective_on,
        impairment.current_depreciation_irr,
    )).subquery()


def accumulated(
    session: Session,
    row: FixedAsset,
    *,
    through_date: date | None = None,
) -> Decimal:
    history = posted_amount_query()
    query = select(func.coalesce(func.sum(history.c.amount), 0)).where(
        history.c.company_id == row.company_id,
        history.c.asset_id == row.id,
    )
    if through_date is not None:
        query = query.where(history.c.document_date <= through_date)
    return row.opening_accumulated_irr + Decimal(session.scalar(query) or 0)


def unimpaired_target(
    session: Session, row: FixedAsset, service: FixedAssetService, through_date: date,
) -> int:
    starting = max(service.in_service_on, row.recognized_on)
    days = max(0, (through_date - starting).days + 1)
    if service.life_days is None:
        return 0
    carrying = int(row.cost_irr - row.opening_accumulated_irr)
    if service.expected_units is not None:
        units = production.total(session, row, starting, through_date)
        return schedule.prorate(
            carrying - int(service.residual_irr), units, int(service.expected_units)
        )
    return schedule.target(
        service.method, starting, service.life_days, days, carrying, int(service.residual_irr)
    )


def expected_accumulated(
    session: Session, row: FixedAsset, service: FixedAssetService | None, through: date,
) -> Decimal:
    assessment = impairment_basis.latest(session, row, through)
    if assessment is None:
        target = unimpaired_target(session, row, service, through) if service is not None else 0
        return row.opening_accumulated_irr + target
    carried = assessment.accumulated_depreciation_irr
    if service is None or service.life_days is None:
        return carried
    starting = max(service.in_service_on, row.recognized_on)
    first_future = max(starting, assessment.effective_on + timedelta(days=1))
    life = max(0, service.life_days - max(0, (first_future - starting).days))
    residual = (
        service.residual_irr if starting > assessment.effective_on else assessment.residual_irr
    )
    elapsed = max(0, (through - first_future).days + 1)
    if service.expected_units is not None:
        used = production.total(session, row, starting, first_future - timedelta(days=1))
        units = production.total(session, row, first_future, through)
        return carried + schedule.prorate(
            max(0, int(assessment.carrying_irr - residual)), units,
            int(service.expected_units) - used,
        )
    return carried + schedule.target(
        service.method, first_future, life, elapsed, int(assessment.carrying_irr), int(residual)
    )


def _earlier_charge(session: Session, row: FixedAsset, period: FiscalMonth) -> Decimal:
    assessment = FixedAssetImpairment
    return Decimal(session.scalar(select(func.sum(assessment.current_depreciation_irr)).where(
        assessment.company_id == row.company_id, assessment.asset_id == row.id,
        assessment.effective_on.between(period.start_date, period.end_date),
    )) or 0)


def _quote(
    session: Session,
    row: FixedAsset,
    period: FiscalMonth,
    *,
    for_posting: bool,
) -> Quote:
    retired_on = register.posted_retirement(session, row)
    if retired_on is not None and (for_posting or period.end_date >= retired_on):
        raise ConflictError("the asset has been retired")
    service = register.commissioning(session, row)
    if service is None:
        raise InvalidInputError(
            "record the in-service date and policy first", field_name="asset_id"
        )
    prior_end = period.start_date - timedelta(days=1)
    prior = accumulated(session, row, through_date=prior_end)
    expected_prior = expected_accumulated(session, row, service, prior_end)
    ending = expected_accumulated(session, row, service, period.end_date)
    earlier_charge = _earlier_charge(session, row, period)
    if period.end_date < row.recognized_on:
        raise InvalidInputError("the fiscal month precedes recognition", field_name="month")
    if for_posting and (
        prior != expected_prior or accumulated(session, row) != prior + earlier_charge
    ):
        raise ConflictError(
            "post depreciation in period order after completing prior periods", field_name="month"
        )
    amount = ending - expected_prior - earlier_charge
    assessment = impairment_basis.latest(session, row, period.end_date)
    impairment = assessment.impairment_irr if assessment is not None else Decimal(0)
    residual = (
        assessment.residual_irr
        if assessment is not None and service.in_service_on <= assessment.effective_on
        else service.residual_irr
    )
    output = (
        production.current(session, row, period) if service.expected_units is not None else None
    )
    return Quote(
        row.id,
        period.fiscal_year,
        period.month,
        period.start_date,
        period.end_date,
        service.in_service_on,
        max(service.in_service_on, row.recognized_on),
        service.method,
        service.life_days,
        money(row.cost_irr),
        money(residual),
        money(row.opening_accumulated_irr),
        money(expected_prior),
        money(amount),
        money(ending),
        money(row.cost_irr - ending - impairment),
        money(earlier_charge),
        money(impairment),
        expected_units=(
            money(service.expected_units) if service.expected_units is not None else None
        ),
        period_units=money(output.units) if output else None,
        production_version=output.version if output else None,
        production_evidence=output.evidence if output else None,
    )


def preview(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    year: int,
    month: int,
) -> Quote:
    access.require("asset_depreciation", "view")
    row = register.asset(session, access, asset_id)
    return _quote(session, row, _period(session, access, year, month), for_posting=False)


def _entry(
    session: Session,
    row: FixedAsset,
    year: int,
    month: int,
) -> FixedAssetDepreciation | None:
    return session.scalar(
        select(FixedAssetDepreciation).where(
            FixedAssetDepreciation.company_id == row.company_id,
            FixedAssetDepreciation.asset_id == row.id,
            FixedAssetDepreciation.fiscal_year == year,
            FixedAssetDepreciation.fiscal_month == month,
        )
    )


def _quote_dict(quote: Quote) -> dict[str, object]:
    result = {
        key: str(value) if isinstance(value, (date, uuid.UUID)) else value
        for key, value in asdict(quote).items()
    }
    # Preserve the signed representation of existing drafts.
    for field in ("expected_units", "period_units", "production_version", "production_evidence"):
        if result[field] is None:
            del result[field]
    for field in ("earlier_charge_in_period_irr", "impairment_irr"):
        if result[field] == "0":
            del result[field]
    return result


def _draft(
    session: Session,
    access: CompanyAccess,
    row: FixedAsset,
    entry: FixedAssetDepreciation,
    quote: Quote,
) -> tuple[DraftInput, dict[str, object]]:
    category = register.category(session, access, row.category_id)
    contra, expense = category.accumulated_account_id, category.expense_account_id
    if contra is None or expense is None:
        raise InvalidInputError(
            "configure depreciation accounts for this asset", field_name="category_id"
        )
    chart.lock_chart(session, access.company_id, for_posting=True)
    accounts = get_accounts(session, access, {contra, expense})
    register._require_account(
        accounts, contra, "credit", ("2",), "accumulated_account_id", detail_free=True
    )
    register._require_account(
        accounts, expense, "debit", ("7", "8"), "expense_account_id", detail_free=True
    )
    operation = {
        "depreciation_id": str(entry.id),
        "quote": _quote_dict(quote),
        "accumulated_account": {"id": str(contra), "version": accounts[contra].version},
        "expense_account": {"id": str(expense), "version": accounts[expense].version},
        "source_journal_id": str(row.source_journal_id),
        "source_version": row.source_version,
    }
    return DraftInput(
        quote.period_end,
        row.branch_id,
        f"استهلاک دارایی {row.code}",
        (
            LineInput(expense, "debit", quote.depreciation_irr, "rial"),
            LineInput(contra, "credit", quote.depreciation_irr, "rial"),
        ),
    ), operation


def _record(
    entry: FixedAssetDepreciation, journal: journals.JournalRecord | None
) -> DepreciationRecord:
    if journal is None or journal.revision.operation is None:
        raise NotFoundError("depreciation journal not found")
    fields = dict(journal.revision.operation["quote"])
    fields["asset_id"] = uuid.UUID(fields["asset_id"])
    for key in ("period_start", "period_end", "in_service_on", "basis_start"):
        fields[key] = date.fromisoformat(fields[key])
    return DepreciationRecord(entry.id, Quote(**fields), journal)


def get(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    year: int,
    month: int,
) -> DepreciationRecord:
    access.require("asset_depreciation", "view")
    row = register.asset(session, access, asset_id)
    entry = _entry(session, row, year, month)
    if entry is None:
        raise NotFoundError("depreciation journal not found")
    return _record(entry, journals.fixed_asset_depreciation_detail(session, access, entry.id))


def prepare(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    year: int,
    month: int,
    *,
    version: int | None,
) -> DepreciationRecord:
    access = lock_current_membership(session, access)
    access.require("asset_depreciation", "view")
    access.require("asset_depreciation", "create")
    row = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{access.company_id}:{row.id}")
    period = _period(session, access, year, month)
    quote = _quote(session, row, period, for_posting=True)
    if quote.depreciation_irr == "0":
        raise InvalidInputError("the fiscal month has no depreciation", field_name="month")
    entry = _entry(session, row, year, month)
    if entry is None:
        entry = FixedAssetDepreciation(
            id=uuid.uuid4(),
            company_id=row.company_id,
            asset_id=row.id,
            fiscal_year=year,
            fiscal_month=month,
            created_by=access.actor.user_id,
        )
        session.add(entry)
        session.flush()
    draft, operation = _draft(session, access, row, entry, quote)
    journal = journals.prepare_fixed_asset_depreciation(
        session,
        access,
        depreciation_id=entry.id,
        draft=draft,
        operation=operation,
        expected_version=version,
    )
    return _record(entry, journal)


def post(
    session: Session,
    access: CompanyAccess,
    asset_id: uuid.UUID,
    year: int,
    month: int,
    *,
    version: int,
    digest: str,
) -> DepreciationRecord:
    access = lock_current_membership(session, access)
    access.require("asset_depreciation", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    row = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{access.company_id}:{row.id}")
    current = get(session, access, asset_id, year, month)
    if current.journal.version != version or current.journal.digest != digest:
        raise ConflictError("depreciation journal version changed", field_name="version")
    if current.journal.journal.posted_at is not None:
        return current
    entry = _entry(session, row, year, month)
    quote = _quote(session, row, _period(session, access, year, month), for_posting=True)
    if quote != current.quote:
        raise ConflictError("the depreciation basis changed", field_name="version")
    posted = journals.post(
        session,
        access,
        journal_id=current.journal.id,
        version=version,
        approved_digest=digest,
        fixed_asset_depreciation_id=entry.id,
    )
    _, operation = _draft(session, access, row, entry, quote)
    if current.journal.revision.operation != operation:
        raise ConflictError("review the current depreciation accounts", field_name="version")
    record_audit(
        session,
        access,
        event="fixed_assets.depreciation_posted",
        detail={"asset_id": str(row.id), "journal_id": str(posted.id), "version": version},
    )
    return _record(entry, posted)
