"""Generation and read-only projection of derived insights; never posts, sends or alters sources."""

import logging

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from . import models as m
from .analysis_insight_detectors import (
    DETECTOR_VERSION,
    forecast_insights,
    narrative_matches,
    statement_insights,
)
from .analysis_insight_models import AnalysisInsight
from .http import paginate
from .native_forecast_models import NativeForecastRun
from .native_reporting_models import NativeStatementRun
from .services import get_entity
from .workflow import serialize_fact

log = logging.getLogger(__name__)
STATEMENT = "native_statement"
FORECAST = "native_forecast"


def _period_filter(period_id: str):
    return NativeStatementRun.snapshot["period_id"].as_string() == period_id


def _previous_statement(db: Session, company: str, run: NativeStatementRun) -> NativeStatementRun | None:
    period_id = run.snapshot.get("period_id")
    period = db.get(m.Period, period_id) if period_id else None
    if period is None or period.company_id != company or not period.previous_period_id:
        return None
    return db.scalar(
        select(NativeStatementRun)
        .where(NativeStatementRun.company_id == company, _period_filter(period.previous_period_id))
        .order_by(NativeStatementRun.created_at.desc(), NativeStatementRun.id.desc())
        .limit(1)
    )


def _store(db, company, source_type, source_id, digest, period_id, items, evidence) -> list[AnalysisInsight]:
    rows = []
    for item in items:
        if not narrative_matches(item["narrative"], item["metrics"]):
            log.warning("insight %s skipped: narrative number not in metrics", item["kind"])
            continue
        duplicate = db.scalar(
            select(AnalysisInsight.id).where(
                AnalysisInsight.company_id == company,
                AnalysisInsight.source_type == source_type,
                AnalysisInsight.source_id == source_id,
                AnalysisInsight.kind == item["kind"],
                AnalysisInsight.detector_version == DETECTOR_VERSION,
            )
        )
        if duplicate:
            continue
        row = AnalysisInsight(
            company_id=company,
            source_type=source_type,
            source_id=source_id,
            source_digest=digest,
            period_id=period_id,
            kind=item["kind"],
            severity=item["severity"],
            detector_version=DETECTOR_VERSION,
            title=item["title"],
            narrative=item["narrative"],
            metrics=item["metrics"],
            evidence=evidence | {"reason_codes": item.get("reason_codes", []), "financial_effect": False},
        )
        db.add(row)
        rows.append(row)
    if rows:
        db.flush()
    return rows


def generate_for_statement(db: Session, company: str, run: NativeStatementRun) -> list[AnalysisInsight]:
    try:
        previous = _previous_statement(db, company, run)
        items = statement_insights(run.snapshot, previous.snapshot if previous else None)
    except Exception:  # detector failure must never block saving the statement
        log.exception("statement insight detection failed for %s", run.id)
        return []
    evidence = {"native_statement_id": run.id, "previous_statement_id": previous.id if previous else None}
    return _store(db, company, STATEMENT, run.id, run.digest, run.snapshot.get("period_id"), items, evidence)


def generate_for_forecast(db: Session, company: str, run: NativeForecastRun) -> list[AnalysisInsight]:
    try:
        items = forecast_insights(run.snapshot)
        statement = db.get(NativeStatementRun, run.native_statement_id)
        period_id = (
            statement.snapshot.get("period_id") if statement and statement.company_id == company else None
        )
    except Exception:
        log.exception("forecast insight detection failed for %s", run.id)
        return []
    evidence = {"native_forecast_id": run.id, "native_statement_id": run.native_statement_id}
    return _store(db, company, FORECAST, run.id, run.digest, period_id, items, evidence)


def _stale(db: Session, row: AnalysisInsight) -> bool:
    if not row.period_id:
        return False
    if row.source_type == STATEMENT:
        source = db.get(NativeStatementRun, row.source_id)
        newer = select(NativeStatementRun.id).where(
            NativeStatementRun.company_id == row.company_id,
            _period_filter(row.period_id),
            NativeStatementRun.created_at > source.created_at,
        )
    else:
        source = db.get(NativeForecastRun, row.source_id)
        newer = (
            select(NativeForecastRun.id)
            .join(NativeStatementRun, NativeStatementRun.id == NativeForecastRun.native_statement_id)
            .where(
                NativeForecastRun.company_id == row.company_id,
                _period_filter(row.period_id),
                NativeForecastRun.created_at > source.created_at,
            )
        )
    return bool(source) and bool(db.scalar(select(exists(newer))))


def public(db: Session, row: AnalysisInsight) -> dict:
    return serialize_fact(row) | {"stale": _stale(db, row)}


def list_insights(db, company, source_type=None, kind=None, period_id=None, limit=50, cursor=None) -> dict:
    filters = []
    if source_type:
        filters.append(AnalysisInsight.source_type == source_type)
    if kind:
        filters.append(AnalysisInsight.kind == kind)
    if period_id:
        filters.append(AnalysisInsight.period_id == period_id)
    return paginate(
        db, AnalysisInsight, company, limit, cursor, filters, transform=lambda row: public(db, row)
    )


def _for_source(db, company, source_type, source_id) -> list[dict]:
    rows = db.scalars(
        select(AnalysisInsight)
        .where(
            AnalysisInsight.company_id == company,
            AnalysisInsight.source_type == source_type,
            AnalysisInsight.source_id == source_id,
        )
        .order_by(AnalysisInsight.kind)
    )
    return [public(db, row) for row in rows]


def current(db: Session, company: str, period_id: str | None = None) -> dict:
    statement_query = select(NativeStatementRun).where(NativeStatementRun.company_id == company)
    forecast_query = select(NativeForecastRun).where(NativeForecastRun.company_id == company)
    if period_id:
        get_entity(db, m.Period, company, period_id)
        statement_query = statement_query.where(_period_filter(period_id))
        forecast_query = forecast_query.join(
            NativeStatementRun, NativeStatementRun.id == NativeForecastRun.native_statement_id
        ).where(_period_filter(period_id))
    statement = db.scalar(
        statement_query.order_by(NativeStatementRun.created_at.desc(), NativeStatementRun.id.desc()).limit(1)
    )
    forecast = db.scalar(
        forecast_query.order_by(NativeForecastRun.created_at.desc(), NativeForecastRun.id.desc()).limit(1)
    )
    return {
        "statement": {"source_id": statement.id, "items": _for_source(db, company, STATEMENT, statement.id)}
        if statement
        else None,
        "forecast": {"source_id": forecast.id, "items": _for_source(db, company, FORECAST, forecast.id)}
        if forecast
        else None,
    }


def detail(db: Session, company: str, insight_id: str) -> dict:
    return public(db, get_entity(db, AnalysisInsight, company, insight_id))
