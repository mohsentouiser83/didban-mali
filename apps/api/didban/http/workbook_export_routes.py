"""Permission-scoped Excel and PDF downloads from authorized table queries."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Query, Response, status
from sqlalchemy.orm import Session

from didban import storage
from didban.http.access_routes import company_scope
from didban.http.errors import ApiError
from didban.http.security import CurrentActor
from didban.http.workbook_routes import XLSX_RESPONSE, workbook_file
from didban.ledger.ledger_reports import Dimension, Filters
from didban.persistence.database import transaction
from didban.persistence.models import Company, CompanySettings
from didban.workbooks import exports, pdf, settings_exports

router = APIRouter(tags=["table exports"])
FiscalYear = Annotated[int | None, Query(ge=1178, le=1633)]
ExportFormat = Annotated[Literal["xlsx", "pdf"], Query(alias="format")]
DOWNLOAD_RESPONSES = {
    200: {
        "description": "Complete authorized table",
        "content": {
            **XLSX_RESPONSE[200]["content"],
            pdf.MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}},
        },
    }
}


@router.get("/api/users/export", response_class=Response, responses=DOWNLOAD_RESPONSES)
def export_installation_users(actor: CurrentActor, file_format: ExportFormat = "xlsx") -> Response:
    with transaction() as session:
        table = settings_exports.installation_users(session, actor)
    if file_format == "xlsx":
        return workbook_file("didban-users.xlsx", exports.xlsx(table))
    return pdf_file(kind="users", table=table, context="دیدبان مالی", title="کاربران نصب")


@router.get(
    "/api/companies/{company_id}/exports/{kind}",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def export_table(
    company_id: uuid.UUID,
    kind: exports.Kind | settings_exports.Kind,
    actor: CurrentActor,
    fiscal_year: FiscalYear = None,
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: uuid.UUID | None = None,
    account_id: uuid.UUID | None = None,
    dimension: Dimension | None = None,
    membership_id: uuid.UUID | None = None,
    journal_status: Annotated[exports.JournalStatus | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    detail: Annotated[str | None, Query(max_length=240)] = None,
    detail_exact: bool = False,
    unit_name: Annotated[str, Query(max_length=40)] = "",
    unit_exact: bool = False,
    unit_factor: Decimal | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id) as (session, access):
        title = None
        if kind == "units":
            title = settings_exports.TITLES[kind]
            table = settings_exports.units(
                session, access, search=search or "", name=unit_name, exact=unit_exact,
                factor=unit_factor,
            )
        elif kind in settings_exports.TITLES:
            settings_kind = cast(settings_exports.Kind, kind)
            title = settings_exports.TITLES[settings_kind]
            table = settings_exports.table_for(
                session,
                access,
                settings_kind,
                fiscal_year=fiscal_year,
                membership_id=membership_id,
            )
        elif kind == "journals":
            table = exports.journal_list(
                session, access, fiscal_year=fiscal_year, status=journal_status, search=search,
                detail=detail, detail_exact=detail_exact,
            )
        elif kind in {"trial-balance", "journal-ledger", "dimension-balances"}:
            table = exports.report(
                session,
                access,
                kind,
                Filters(fiscal_year, start_date, end_date, branch_id),
                account_id=account_id,
                dimension=dimension,
            )
        else:
            table = exports.references(
                session,
                access,
                cast(exports.ReferenceKind, kind),
                branch_id=branch_id,
                dimension=dimension,
            )
        if file_format == "xlsx":
            return workbook_file(f"didban-{kind}.xlsx", exports.xlsx(table))
        letterhead = company_letterhead(session, company_id)
        table = replace(table, rows=tuple(table.rows))
    return pdf_file(
        kind=kind, table=table, context=letterhead.name, title=title, letterhead=letterhead
    )


def pdf_file(
    *,
    kind: str,
    table: exports.ExportTable,
    context: str,
    title: str | None,
    letterhead: pdf.Letterhead | None = None,
) -> Response:
    try:
        content = pdf.render_pdf(
            company=context, kind=kind, table=table, title=title, letterhead=letterhead
        )
    except pdf.PdfUnavailableError as exc:
        raise ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, "pdf_unavailable", str(exc)) from exc
    return Response(
        content,
        media_type=pdf.MEDIA_TYPE,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'attachment; filename="didban-{kind}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def company_letterhead(session: Session, company_id: uuid.UUID) -> pdf.Letterhead:
    """Load published stationery after the company export has been authorized."""
    settings = session.get(CompanySettings, company_id)
    if settings is None:
        company = session.get(Company, company_id)
        if company is None:
            raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", "company not found")
        return pdf.Letterhead(company.name, None, None, None, None, None)

    logo = None
    if settings.logo_storage_key and settings.logo_sha256 and settings.logo_content_type:
        try:
            content = storage.read(settings.logo_storage_key, settings.logo_sha256)
        except OSError as exc:
            raise ApiError(
                status.HTTP_503_SERVICE_UNAVAILABLE, "pdf_unavailable",
                "company letterhead logo is unavailable",
            ) from exc
        logo = (content, settings.logo_content_type)
    return pdf.Letterhead(
        name=settings.legal_name,
        address=settings.address,
        phone=settings.phone,
        national_id=settings.national_id,
        economic_code=settings.economic_code,
        footer=settings.letterhead_footer,
        logo=logo,
    )


def company_file(
    session: Session,
    company_id: uuid.UUID,
    key: str,
    title: str,
    table: exports.ExportTable,
    file_format: str,
) -> Response:
    if file_format == "pdf":
        letterhead = company_letterhead(session, company_id)
        return pdf_file(
            kind=key,
            table=replace(table, rows=tuple(table.rows)),
            context=letterhead.name,
            title=title,
            letterhead=letterhead,
        )
    return workbook_file(f"didban-{key}.xlsx", exports.xlsx(table))
