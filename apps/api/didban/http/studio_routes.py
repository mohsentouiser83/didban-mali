"""Saved reports, dashboard definitions, immutable captures, and exports."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from didban.access.service import Actor, CompanyAccess
from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.standard_report_routes import REPORT_DOWNLOADS, ReportFormat, download
from didban.http.workbook_export_routes import company_letterhead
from didban.ledger.statement_rows import ReportRow
from didban.reporting import report_language, standard, studio, studio_charts

router = APIRouter(prefix="/api/companies/{company_id}/report-studio", tags=["report studio"])
Version = Annotated[int, Path(ge=1)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_key: studio.Name
    definition: studio.Definition


class Revise(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    definition: studio.Definition


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    digest: Digest


class Dashboard(Approval):
    mode: Literal["fixed", "live"] = "fixed"
    default_for_profiles: list[str] = Field(default_factory=list, max_length=100)


class Propose(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: Annotated[str, Field(min_length=1, max_length=report_language.MAX_PROMPT_LENGTH)]
    period: studio.Period


_CONCURRENT_CAPTURE_CONSTRAINTS = {
    "studio_reports_company_id_owner_id_request_key_key",
    "studio_report_versions_pkey",
}
_CAPTURE_ATTEMPTS = 3


def _capture(
    company_id: uuid.UUID,
    actor: Actor,
    write: Callable[[Session, CompanyAccess], studio.Saved],
) -> studio.Saved:
    for attempt in range(_CAPTURE_ATTEMPTS):
        try:
            with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
                return write(session, access)
        except DBAPIError as exc:
            code = getattr(exc.orig, "sqlstate", None)
            diagnostics = getattr(exc.orig, "diag", None)
            duplicate = code == "23505" and getattr(diagnostics, "constraint_name", None) in (
                _CONCURRENT_CAPTURE_CONSTRAINTS
            )
            if attempt == _CAPTURE_ATTEMPTS - 1 or (
                not duplicate and code not in {"40001", "40P01"}
            ):
                raise
    raise RuntimeError("report capture retries exhausted")


@router.post("/preview")
def preview(company_id: uuid.UUID, actor: CurrentActor, body: studio.Definition) -> standard.Report:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return studio.preview(session, access, body)


@router.post("/proposals")
def propose(company_id: uuid.UUID, actor: CurrentActor, body: Propose) -> report_language.Proposal:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return report_language.propose(session, access, body.text, body.period)


@router.get("")
def list_reports(company_id: uuid.UUID, actor: CurrentActor) -> list[studio.Summary]:
    with company_scope(actor, company_id) as (session, access):
        return studio.list_reports(session, access)


@router.post("", status_code=201)
def create(company_id: uuid.UUID, actor: CurrentActor, body: Create) -> studio.Saved:
    return _capture(
        company_id,
        actor,
        lambda session, access: studio.create(
            session,
            access,
            body.request_key,
            body.definition,
        ),
    )


@router.get("/{report_id}")
def read(company_id: uuid.UUID, actor: CurrentActor, report_id: uuid.UUID) -> studio.Saved:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return studio.read(session, access, report_id)


@router.put("/{report_id}")
def revise(
    company_id: uuid.UUID, actor: CurrentActor, report_id: uuid.UUID, body: Revise
) -> studio.Saved:
    return _capture(
        company_id,
        actor,
        lambda session, access: studio.revise(
            session,
            access,
            report_id,
            body.version,
            body.definition,
        ),
    )


@router.delete("/{report_id}")
def archive(
    company_id: uuid.UUID, actor: CurrentActor, report_id: uuid.UUID,
    version: Annotated[int, Query(ge=1)],
) -> bool:
    with company_scope(actor, company_id) as (session, access):
        return studio.archive(session, access, report_id, version)


@router.get("/{report_id}/versions/{version}")
def read_version(
    company_id: uuid.UUID,
    actor: CurrentActor,
    report_id: uuid.UUID,
    version: Version,
) -> studio.Saved:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return studio.read(session, access, report_id, version=version)


@router.post("/{report_id}/versions/{version}/approve")
def approve(
    company_id: uuid.UUID,
    actor: CurrentActor,
    report_id: uuid.UUID,
    version: Version,
    body: Approval,
) -> studio.Saved:
    with company_scope(actor, company_id) as (session, access):
        return studio.approve(session, access, report_id, version, body.digest)


@router.post("/{report_id}/versions/{version}/dashboard")
def set_dashboard(
    company_id: uuid.UUID,
    actor: CurrentActor,
    report_id: uuid.UUID,
    version: Version,
    body: Dashboard,
) -> studio.Saved:
    return _capture(
        company_id,
        actor,
        lambda session, access: studio.set_dashboard(
            session, access, report_id, version, body.digest, body.mode, body.default_for_profiles
        ),
    )


@router.get(
    "/{report_id}/versions/{version}/export",
    response_class=Response,
    responses=REPORT_DOWNLOADS,
)
def export(
    company_id: uuid.UUID,
    actor: CurrentActor,
    report_id: uuid.UUID,
    version: Version,
    file_format: ReportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        saved = studio.read(session, access, report_id, version=version, export=True)
        letterhead = company_letterhead(session, company_id) if file_format == "pdf" else None
    return download(saved.report, file_format, letterhead=letterhead)


@router.get("/{report_id}/versions/{version}/widgets/{widget_index}/evidence")
def drill(
    company_id: uuid.UUID,
    actor: CurrentActor,
    report_id: uuid.UUID,
    version: Version,
    widget_index: Annotated[int, Path(ge=0, le=31)],
    group: Annotated[str | None, Query(max_length=400)] = None,
    pivot: Annotated[str | None, Query(max_length=400)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ReportRow]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return studio.drill(
            session,
            access,
            report_id,
            version,
            widget_index=widget_index,
            group=group,
            pivot=pivot,
            offset=offset,
            limit=limit,
        )


@router.post("/preview/widgets/{widget_index}/dataset")
def preview_widget_dataset(
    company_id: uuid.UUID,
    actor: CurrentActor,
    widget_index: Annotated[int, Path(ge=0, le=31)],
    body: studio.Definition,
) -> studio_charts.Dataset:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return studio_charts.preview(session, access, body, widget_index)


@router.get("/{report_id}/versions/{version}/widgets/{widget_index}/dataset")
def widget_dataset(
    company_id: uuid.UUID,
    actor: CurrentActor,
    report_id: uuid.UUID,
    version: Version,
    widget_index: Annotated[int, Path(ge=0, le=31)],
) -> studio_charts.Dataset:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return studio_charts.saved(session, access, report_id, version, widget_index)


@router.get("/{report_id}/widgets/{widget_index}/dataset")
def current_widget_dataset(
    company_id: uuid.UUID,
    actor: CurrentActor,
    report_id: uuid.UUID,
    widget_index: Annotated[int, Path(ge=0, le=31)],
) -> studio_charts.Dataset:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return studio_charts.saved(session, access, report_id, None, widget_index)
