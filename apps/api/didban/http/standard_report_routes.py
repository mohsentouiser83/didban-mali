"""Standard report reads and exports on a consistent, company-scoped snapshot."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.workbook_export_routes import DOWNLOAD_RESPONSES, pdf_file
from didban.http.workbook_routes import workbook_file
from didban.ledger import ledger_reports, statement_rows
from didban.persistence.models import Company
from didban.reporting import operational, standard
from didban.workbooks import exports, report_exports

router = APIRouter(prefix="/api/companies/{company_id}/standard-reports", tags=["standard reports"])
Version = Annotated[str, Query(pattern=r"^[0-9a-f]{64}$")]


def _filters(
    fiscal_year: Annotated[int | None, Query(ge=1300, le=1700)] = None,
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: uuid.UUID | None = None,
) -> ledger_reports.Filters:
    return ledger_reports.Filters(fiscal_year, start_date, end_date, branch_id)


Filters = Annotated[ledger_reports.Filters, Depends(_filters)]


@router.get("")
def catalog(company_id: uuid.UUID, actor: CurrentActor) -> dict[standard.Kind, str]:
    with company_scope(actor, company_id) as (_, access):
        access.require("reports", "view")
        return {
            kind: label
            for kind, label in standard.TITLES.items()
            if all(access.can(module, "view") for module in operational.MODULES.get(kind, ()))
        }


@router.get("/{kind}")
def read(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: standard.Kind,
    filters: Filters,
    source_version: Version | None = None,
) -> standard.Report:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        report = standard.run(session, access, kind, filters)
        standard.verify_version(report, source_version)
        return report


@router.get("/{kind}/compare")
def compare(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: statement_rows.Kind,
    filters: Filters,
    comparison_fiscal_year: Annotated[int | None, Query(ge=1300, le=1700)] = None,
    comparison_start_date: date | None = None,
    comparison_end_date: date | None = None,
) -> standard.Comparison:
    prior = ledger_reports.Filters(
        comparison_fiscal_year,
        comparison_start_date,
        comparison_end_date,
        filters.branch_id,
    )
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return standard.compare(session, access, kind, filters, prior)


@router.get("/{kind}/accounts/{account_id}/evidence")
def account_evidence(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: statement_rows.Kind,
    account_id: uuid.UUID,
    filters: Filters,
    source_version: Version,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[standard.JournalEvidence]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return standard.account_evidence(
            session,
            access,
            kind,
            filters,
            account_id=account_id,
            source_version=source_version,
            offset=offset,
            limit=limit,
        )


ReportFormat = Annotated[Literal["xlsx", "pdf", "csv"], Query(alias="format")]
REPORT_DOWNLOADS = {
    200: {
        **DOWNLOAD_RESPONSES[200],
        "content": {
            **DOWNLOAD_RESPONSES[200]["content"],
            "text/csv": {"schema": {"type": "string", "format": "binary"}},
        },
    },
}


@router.get("/{kind}/export", response_class=Response, responses=REPORT_DOWNLOADS)
def export(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: standard.Kind,
    filters: Filters,
    file_format: ReportFormat = "xlsx",
    source_version: Version | None = None,
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        report = standard.run(session, access, kind, filters, permission="export")
        standard.verify_version(report, source_version)
        company = session.get(Company, company_id)
        assert company is not None  # noqa: S101 - company scope has already loaded the company
        company_name = company.name
    return download(report, company_name, file_format)


def download(report: standard.Report, company_name: str, file_format: str) -> Response:
    kind = report.kind
    table = report_exports.table_for(report)
    if file_format == "pdf":
        return pdf_file(
            kind="standard-report", table=table, context=company_name, title=report.title
        )
    if file_format == "csv":
        return Response(
            report_exports.csv_bytes(table),
            media_type="text/csv",
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": f'attachment; filename="didban-{kind}.csv"',
                "X-Content-Type-Options": "nosniff",
            },
        )
    return workbook_file(f"didban-{kind}.xlsx", exports.xlsx(table))
