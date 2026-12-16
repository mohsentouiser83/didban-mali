"""Private, specialized document intake for invoice previews and reviewed drafts."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Path, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from didban.access.permissions import TRADE_ORDER_MODULES
from didban.assistant import intake, invoice_hints, invoice_workbook, service
from didban.http.access_routes import company_scope
from didban.http.errors import ApiError
from didban.http.security import CurrentActor
from didban.http.workbook_routes import XLSX_RESPONSE, workbook_file
from didban.trade.orders import OrderKind

router = APIRouter(prefix="/api/companies/{company_id}/invoice-intake", tags=["invoice intake"])


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    invoice: service.Invoice


def _start(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: OrderKind,
    media_type: str,
    content: bytes,
) -> intake.Intake:
    with company_scope(actor, company_id) as (session, access):
        return intake.start(session, access, kind, media_type, content)


@router.post("/sources/{kind}", status_code=201)
async def upload(
    company_id: uuid.UUID,
    actor: CurrentActor,
    kind: OrderKind,
    request: Request,
) -> intake.Intake:
    media_type, content = await read_invoice_source(request)
    return await run_in_threadpool(_start, company_id, actor, kind, media_type, content)


async def read_invoice_source(request: Request) -> tuple[str, bytes]:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > intake.MAX_BYTES:
            raise ApiError(
                status.HTTP_413_CONTENT_TOO_LARGE,
                "invoice_source_too_large",
                "invoice source exceeds 5 MiB",
                field="file",
            )
        content.extend(chunk)
    return media_type, bytes(content)


@router.get("/templates/{kind}/xlsx", response_class=Response, responses=XLSX_RESPONSE)
def template(company_id: uuid.UUID, kind: OrderKind, actor: CurrentActor) -> Response:
    with company_scope(actor, company_id) as (_, access):
        access.require(TRADE_ORDER_MODULES[kind], "create")
        return workbook_file("didban-invoice-template.xlsx", invoice_workbook.template())


class WorkbookMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    mapping: invoice_workbook.Mapping


@router.post("/{source_id}/workbook-mapping")
def workbook_mapping(
    company_id: uuid.UUID,
    actor: CurrentActor,
    source_id: uuid.UUID,
    body: WorkbookMapping,
) -> intake.Intake:
    with company_scope(actor, company_id) as (session, access):
        return intake.map_workbook(
            session,
            access,
            source_id,
            version=body.version,
            approved_digest=body.digest,
            mapping=body.mapping,
        )


@router.get("/{source_id}")
def get(company_id: uuid.UUID, actor: CurrentActor, source_id: uuid.UUID) -> intake.Intake:
    with company_scope(actor, company_id) as (session, access):
        return intake.get(session, access, source_id)


@router.get("/{source_id}/versions/{version}")
def version(
    company_id: uuid.UUID,
    actor: CurrentActor,
    source_id: uuid.UUID,
    version: Annotated[int, Path(ge=1)],
) -> intake.Intake:
    with company_scope(actor, company_id) as (session, access):
        return intake.get(session, access, source_id, version=version)


@router.get("/{source_id}/versions/{version}/review-hints")
def review_hints(
    company_id: uuid.UUID,
    actor: CurrentActor,
    source_id: uuid.UUID,
    version: Annotated[int, Path(ge=1)],
) -> invoice_hints.Hints:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return invoice_hints.read(session, access, source_id, version)


@router.get("/{source_id}/source", response_class=Response)
def source(company_id: uuid.UUID, actor: CurrentActor, source_id: uuid.UUID) -> Response:
    with company_scope(actor, company_id) as (session, access):
        media_type, content = intake.download(session, access, source_id)
    extension = {
        "application/pdf": "pdf",
        "image/png": "png",
        "image/jpeg": "jpg",
        invoice_workbook.MEDIA_TYPE: "xlsx",
    }[media_type]
    return Response(
        content,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'attachment; filename="invoice-source.{extension}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


@router.post("/{source_id}/confirm")
def confirm(
    company_id: uuid.UUID,
    actor: CurrentActor,
    source_id: uuid.UUID,
    body: Review,
) -> intake.Intake:
    with company_scope(actor, company_id) as (session, access):
        return intake.confirm(
            session,
            access,
            source_id,
            version=body.version,
            approved_digest=body.digest,
            invoice=body.invoice,
        )
