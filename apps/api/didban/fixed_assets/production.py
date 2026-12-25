"""Versioned monthly production evidence for units-of-production depreciation."""

import uuid
from datetime import date, timedelta

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError
from didban.fixed_assets import impairment_basis, register
from didban.ledger import journals, periods
from didban.ledger.journal_inputs import required_text
from didban.persistence.fixed_asset_models import (
    FixedAsset,
    FixedAssetDepreciation,
    FixedAssetProduction,
)
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import FiscalMonth
from didban.trade.orders import lock_current_membership

Output = FixedAssetProduction


def current(session: Session, asset: FixedAsset, period: FiscalMonth) -> Output | None:
    return session.scalar(
        select(Output).where(
            Output.company_id == asset.company_id,
            Output.asset_id == asset.id,
            Output.fiscal_year == period.fiscal_year,
            Output.fiscal_month == period.month,
        ).order_by(Output.version.desc()).limit(1)
    )


def total(session: Session, asset: FixedAsset, start: date, through: date) -> int:
    if through < start:
        return 0
    latest = select(
        Output.fiscal_year, Output.fiscal_month, Output.units,
    ).where(
        Output.company_id == asset.company_id, Output.asset_id == asset.id,
    ).distinct(Output.fiscal_year, Output.fiscal_month).order_by(
        Output.fiscal_year, Output.fiscal_month, Output.version.desc(),
    ).subquery()
    months = session.execute(select(FiscalMonth, latest.c.units).outerjoin(
        latest, and_(
            latest.c.fiscal_year == FiscalMonth.fiscal_year,
            latest.c.fiscal_month == FiscalMonth.month,
        ),
    ).where(
        FiscalMonth.company_id == asset.company_id,
        FiscalMonth.end_date >= start,
        FiscalMonth.start_date <= through,
    ).order_by(FiscalMonth.start_date))
    count = 0
    covered = start.toordinal() - 1
    for month, units in months:
        if units is None or month.start_date.toordinal() > covered + 1:
            raise InvalidInputError(
                "record production for every preceding month", field_name="month"
            )
        if month.end_date > through:
            raise InvalidInputError(
                "monthly production requires a month-end valuation", field_name="month"
            )
        count += int(units)
        covered = month.end_date.toordinal()
    if covered != through.toordinal():
        raise InvalidInputError("missing production period", field_name="month")
    return count


def save(
    session: Session, access: CompanyAccess, asset_id: uuid.UUID, period: FiscalMonth,
    *, version: int, units: str, evidence: str,
) -> Output:
    access = lock_current_membership(session, access)
    access.require("asset_depreciation", "view")
    access.require("asset_depreciation", "create")
    asset = register.asset(session, access, asset_id)
    register.lock(session, f"didban.fixed_asset.activity:{access.company_id}:{asset.id}")
    service = register.commissioning(session, asset)
    if service is None or service.method != "units_of_production":
        raise InvalidInputError("asset does not use production depreciation", field_name="units")
    start = max(service.in_service_on, asset.recognized_on)
    if period.end_date < start or register.posted_retirement(session, asset) is not None:
        raise ConflictError("production is outside the service period", field_name="month")
    periods.require_open_for_commit(
        session, access, year=period.fiscal_year, document_date=period.end_date,
    )
    prior = current(session, asset, period)
    if version != (prior.version if prior else 0):
        raise ConflictError("production version changed", field_name="version")
    assessment = impairment_basis.latest(session, asset)
    posted = session.scalar(select(Journal.id).join(
        FixedAssetDepreciation,
        Journal.fixed_asset_depreciation_id == FixedAssetDepreciation.id,
    ).join(JournalVersion, journals.current_revision_join()).where(
        FixedAssetDepreciation.company_id == asset.company_id,
        FixedAssetDepreciation.asset_id == asset.id,
        Journal.posted_at.is_not(None),
        JournalVersion.document_date >= period.start_date,
    ).limit(1))
    if posted or (assessment and assessment.effective_on >= period.start_date):
        raise ConflictError("production is already used by a posted journal", field_name="month")
    quantity = int(units)
    previous = total(session, asset, start, period.start_date - timedelta(days=1))
    later = session.scalar(select(FiscalMonth.end_date).join(
        Output, (Output.company_id == FiscalMonth.company_id)
        & (Output.fiscal_year == FiscalMonth.fiscal_year)
        & (Output.fiscal_month == FiscalMonth.month),
    ).where(
        Output.company_id == asset.company_id, Output.asset_id == asset.id,
        FiscalMonth.start_date > period.end_date,
    ).order_by(FiscalMonth.end_date.desc()).limit(1))
    future = total(session, asset, period.end_date + timedelta(days=1), later) if later else 0
    if previous + quantity + future > int(service.expected_units):
        raise InvalidInputError("production exceeds expected capacity", field_name="units")
    evidence = required_text(evidence, "evidence", maximum=240)
    if prior and prior.units == quantity and prior.evidence == evidence:
        return prior
    entry = Output(
        company_id=asset.company_id, asset_id=asset.id, fiscal_year=period.fiscal_year,
        fiscal_month=period.month, version=version + 1, units=quantity,
        evidence=evidence, recorded_by=access.actor.user_id,
    )
    session.add(entry)
    session.flush()
    record_audit(session, access, event="fixed_assets.production_recorded", detail={
        "asset_id": str(asset.id), "year": period.fiscal_year, "month": period.month,
        "version": entry.version,
    })
    return entry
