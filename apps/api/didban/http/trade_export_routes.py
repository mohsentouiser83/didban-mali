"""Complete table exports for trade records and journal line detail."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.workbook_export_routes import DOWNLOAD_RESPONSES, ExportFormat, company_file
from didban.trade import documents, orders
from didban.workbooks import posting_exports, trade_exports

router = APIRouter(prefix="/api/companies/{company_id}/exports", tags=["table exports"])
_POSTING_TITLES = {
    "lines": "ردیف‌های بررسی ثبت",
    "entries": "آرتیکل‌های سند حسابداری",
    "matches": "تطبیق ردیف‌های بررسی ثبت",
    "layers": "لایه‌های بهای موجودی",
}


@router.get(
    "/trade/{kind}/orders",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def order_list(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: orders.OrderKind,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = trade_exports.order_list(session, access, kind)
        title = "فهرست سفارش‌ها"  # noqa: RUF001
        return company_file(session, company_id, "trade-orders", title, table, file_format)


@router.get(
    "/trade/{kind}/orders/{order_id}/lines",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def order_lines(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = trade_exports.order_lines(session, access, kind, order_id)
        return company_file(session, company_id, "order-lines", "ردیف‌های سفارش", table, file_format)


@router.get(
    "/trade/{kind}/orders/{order_id}/documents/{document_type}",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def document_list(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    warehouse_id: uuid.UUID | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = trade_exports.document_list(
            session, access, kind, order_id, document_type, warehouse_id
        )
        return company_file(
            session, company_id, "trade-documents", "مدارک سفارش", table, file_format
        )


@router.get(
    "/trade/{kind}/orders/{order_id}/documents/{document_type}/{document_id}/lines",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def document_lines(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    document_id: uuid.UUID,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = trade_exports.document_lines(
            session, access, kind, order_id, document_type, document_id
        )
        return company_file(
            session, company_id, "trade-document-lines", "ردیف‌های مدرک سفارش", table, file_format
        )


@router.get(
    "/trade/{kind}/orders/{order_id}/documents/{document_type}/{document_id}/matches",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def document_matches(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    document_id: uuid.UUID,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = trade_exports.document_matches(
            session, access, kind, order_id, document_type, document_id
        )
        return company_file(
            session,
            company_id,
            "trade-document-matches",
            "تطبیق ردیف‌های مدرک سفارش",
            table,
            file_format,
        )


@router.get(
    "/trade/{kind}/orders/{order_id}/documents/{document_type}/{document_id}/posting/{section}",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def posting_review(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    document_id: uuid.UUID,
    section: posting_exports.Section,
    version: Annotated[int | None, Query(ge=1)] = None,
    digest: Annotated[str | None, Query(pattern=r"^[a-f0-9]{64}$")] = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = posting_exports.posting_table(
            session,
            access,
            kind,
            order_id,
            document_type,
            document_id,
            section,
            version=version,
            digest=digest,
        )
        return company_file(
            session,
            company_id,
            f"trade-posting-{section}",
            _POSTING_TITLES[section],
            table,
            file_format,
        )


@router.get(
    "/journals/{journal_id}/lines",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def journal_lines(
    company_id: uuid.UUID,
    actor: CurrentActor,
    journal_id: uuid.UUID,
    version: Annotated[int | None, Query(ge=1)] = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = trade_exports.journal_lines(session, access, journal_id, version)
        return company_file(
            session, company_id, "journal-lines", "ردیف‌های سند حسابداری", table, file_format
        )
