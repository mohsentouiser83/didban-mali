"""Permission-scoped data-readiness and periodic financial review."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from didban.company import service as companies
from didban.errors import ConflictError
from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.standard_report_routes import Filters, Version
from didban.http.workbook_export_routes import DOWNLOAD_RESPONSES, ExportFormat, company_file
from didban.ledger import ledger_reports
from didban.reporting import (
    collection_review,
    commercial_review,
    discount_scenarios,
    explanations,
    idle_stock,
    margin_variance,
    profitability,
    readiness,
    replenishment_scenarios,
)
from didban.treasury import forecast
from didban.workbooks import collection_exports, margin_exports, profitability_exports

router = APIRouter(prefix="/api/companies/{company_id}/financial-review", tags=["financial review"])


@router.get("/readiness")
def read(company_id: uuid.UUID, as_of: date, actor: CurrentActor) -> readiness.DecisionReadiness:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return readiness.read(session, access, as_of)


@router.get("/explanations/{topic}")
def explain(
    company_id: uuid.UUID,
    topic: explanations.Topic,
    as_of: date,
    actor: CurrentActor,
    source_version: Version | None = None,
) -> explanations.Explanation:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return explanations.explain(session, access, topic, as_of, source_version=source_version)


def _prior_filters(
    filters: Filters,
    comparison_fiscal_year: Annotated[int | None, Query(ge=1300, le=1700)] = None,
    comparison_start_date: date | None = None,
    comparison_end_date: date | None = None,
) -> ledger_reports.Filters:
    return ledger_reports.Filters(
        comparison_fiscal_year, comparison_start_date, comparison_end_date, filters.branch_id
    )


PriorFilters = Annotated[ledger_reports.Filters, Depends(_prior_filters)]


@router.get("/margin-comparison")
def compare_margin(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: Filters,
    previous: PriorFilters,
) -> commercial_review.MarginComparison:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return commercial_review.compare_margin(session, access, filters, previous)


@router.get("/margin-variance")
def compare_delivery_margin(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: Filters,
    previous: PriorFilters,
) -> margin_variance.Variance:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return margin_variance.compare(session, access, filters, previous)


@router.get("/margin-variance/evidence")
def delivery_margin_evidence(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: Filters,
    previous: PriorFilters,
    source_version: Version,
    period: margin_variance.PeriodName = "current",
    item_id: uuid.UUID | None = None,
    unit: Annotated[str | None, Query(min_length=1, max_length=40)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> margin_variance.Evidence:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return margin_variance.evidence(
            session,
            access,
            filters,
            previous,
            period_name=period,
            source_version=source_version,
            item_id=item_id,
            unit=unit,
            offset=offset,
            limit=limit,
        )


@router.get("/margin-variance/export", response_class=Response, responses=DOWNLOAD_RESPONSES)
def export_delivery_margin(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: Filters,
    previous: PriorFilters,
    source_version: Version | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        access.require("reports", "export")
        result = margin_variance.compare(session, access, filters, previous)
        if source_version is not None and source_version != result.source_version:
            raise ConflictError("margin analysis evidence changed", field_name="source_version")
        unit = companies.ensure_settings(session, access).display_unit
        table = margin_exports.variance_table(result, unit)
        return company_file(
            session,
            company_id,
            "margin-variance",
            "تفکیک تغییر سود فروش",
            table,
            file_format,
        )


@router.get("/profitability/{by}")
def commercial_profitability(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: Filters,
    by: profitability.By,
) -> profitability.Report:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return profitability.report(session, access, by, filters)


@router.get(
    "/profitability/{by}/export",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def export_profitability(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: Filters,
    by: profitability.By,
    source_version: Version | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        access.require("reports", "export")
        result = profitability.report(session, access, by, filters)
        if source_version is not None and source_version != result.source_version:
            raise ConflictError("profitability evidence changed", field_name="source_version")
        unit = companies.ensure_settings(session, access).display_unit
        table = profitability_exports.profitability_table(result, unit)
        return company_file(
            session,
            company_id,
            "profitability",
            "سودآوری فروش",
            table,
            file_format,
        )


@router.get("/profitability/{by}/evidence")
def profitability_evidence(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: Filters,
    by: profitability.By,
    source_version: Version,
    group_id: uuid.UUID | None = None,
    unassigned: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> profitability.Evidence:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return profitability.evidence(
            session,
            access,
            by,
            filters,
            source_version=source_version,
            group_id=group_id,
            unassigned=unassigned,
            offset=offset,
            limit=limit,
        )


@router.get("/idle-stock")
def read_idle_stock(
    company_id: uuid.UUID,
    actor: CurrentActor,
    as_of: date,
    idle_days: Annotated[int, Query(ge=1)] = 30,
    branch_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    source_version: Version | None = None,
) -> idle_stock.Report:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return idle_stock.read(
            session, access, as_of=as_of, idle_days=idle_days, branch_id=branch_id,
            limit=limit, offset=offset, source_version=source_version,
        )


@router.get("/idle-stock/export", response_class=Response, responses=DOWNLOAD_RESPONSES)
def export_idle_stock(
    company_id: uuid.UUID,
    actor: CurrentActor,
    as_of: date,
    idle_days: Annotated[int, Query(ge=1)] = 30,
    branch_id: uuid.UUID | None = None,
    source_version: Version | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        access.require("reports", "export")
        result = idle_stock.read(
            session, access, as_of=as_of, idle_days=idle_days, branch_id=branch_id,
            limit=None, offset=0, source_version=source_version,
        )
        unit = companies.ensure_settings(session, access).display_unit
        return company_file(
            session, company_id, "idle-stock", "ارزش موجودی کم‌گردش",
            profitability_exports.idle_stock_table(result, unit), file_format,
        )


@router.post("/replenishment-scenarios")
def compare_replenishment(
    company_id: uuid.UUID,
    actor: CurrentActor,
    assumptions: replenishment_scenarios.Assumptions,
) -> replenishment_scenarios.Comparison:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return replenishment_scenarios.compare(session, access, assumptions)


@router.post("/discount-scenarios")
def compare_discounts(
    company_id: uuid.UUID,
    actor: CurrentActor,
    assumptions: discount_scenarios.Assumptions,
) -> discount_scenarios.Comparison:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return discount_scenarios.compare(session, access, assumptions)


@router.get("/collections-priority")
def collections_priority(
    company_id: uuid.UUID,
    as_of: date,
    actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    source_version: Version | None = None,
) -> collection_review.Review:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return collection_review.read(
            session, access, as_of, limit=limit, offset=offset, source_version=source_version
        )


@router.get("/collections-priority/export", response_class=Response, responses=DOWNLOAD_RESPONSES)
def export_collections_priority(
    company_id: uuid.UUID,
    as_of: date,
    actor: CurrentActor,
    source_version: Version | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        access.require("reports", "export")
        result = collection_review.read(
            session, access, as_of, limit=None, source_version=source_version
        )
        unit = companies.ensure_settings(session, access).display_unit
        return company_file(
            session, company_id, "collections-priority", "اولویت پیگیری وصول",
            collection_exports.table(result, unit), file_format,
        )


class ComparePromise(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: date
    invoice_id: uuid.UUID
    source_version: str = Field(pattern=r"^[0-9a-f]{64}$")


@router.post("/collections-priority/compare", response_model=forecast.CashForecast)
def compare_collection_promise(
    company_id: uuid.UUID, actor: CurrentActor, body: ComparePromise,
) -> forecast.CashForecast:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return collection_review.compare_promise(
            session, access, body.as_of, body.invoice_id, body.source_version
        )


@router.get("/{cadence}")
def review(
    company_id: uuid.UUID,
    as_of: date,
    cadence: Literal["daily", "weekly", "monthly"],
    filters: Filters,
    actor: CurrentActor,
) -> readiness.FinancialReview:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        period = (
            filters if filters.fiscal_year is not None or filters.start_date is not None else None
        )
        return readiness.review(session, access, as_of=as_of, cadence=cadence, period=period)
