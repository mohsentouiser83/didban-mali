"""Specialized workbook templates, review, confirmation, and source evidence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import quote, unquote

from fastapi import APIRouter, Header, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from didban.access.service import Actor
from didban.http.access_routes import company_scope
from didban.http.errors import ApiError
from didban.http.security import CurrentActor
from didban.workbooks import service, workbook
from didban.workbooks.targets import Effect, Kind

router = APIRouter(prefix="/api/companies/{company_id}/imports/{kind}", tags=["workbook imports"])
SourceName = Annotated[
    str | None,
    Header(alias="X-Didban-Source-Name", max_length=service.MAX_FILENAME_LENGTH * 12),
]
FileName = Annotated[str | None, Query(min_length=1, max_length=service.MAX_FILENAME_LENGTH)]
Version = Annotated[int, Field(strict=True, ge=1)]


class WorkbookOut(BaseModel):
    id: uuid.UUID
    kind: Kind
    mode: service.Mode
    filename: str
    sha256: str
    size_bytes: int
    version: int
    status: service.State
    fields: tuple[workbook.Field, ...]
    created_at: datetime
    sheets: list[workbook.Sheet] = Field(default_factory=list)
    mapping: workbook.Mapping | None = None
    mapping_source: str | None = None
    mapping_model_version: str | None = None
    mapping_warning: str | None = None
    rows: list[workbook.Row] = Field(default_factory=list)
    effects: list[Effect] = Field(default_factory=list)
    error: str | None = None
    confirmed_version: int | None = None


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version


class MappingRequest(ConfirmRequest):
    sheet: str = Field(min_length=1, max_length=31)
    columns: dict[str, Annotated[int, Field(ge=1, le=workbook.MAX_COLUMNS)]] = Field(
        min_length=1, max_length=workbook.MAX_COLUMNS
    )
    header_row: int = Field(default=1, ge=1, le=workbook.MAX_HEADER_ROWS)


def _out(item: service.ImportView) -> WorkbookOut:
    return WorkbookOut(
        id=item.id,
        kind=item.kind,
        mode=item.mode,
        filename=item.filename,
        sha256=item.sha256,
        size_bytes=item.size_bytes,
        version=item.version,
        status=item.status,
        fields=item.fields,
        created_at=item.created_at,
        **item.snapshot,
    )


def workbook_file(filename: str, content: bytes) -> Response:
    return Response(
        content,
        media_type=workbook.MEDIA_TYPE,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
            "X-Content-Type-Options": "nosniff",
        },
    )


XLSX_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Excel workbook",
        "content": {workbook.MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}},
    }
}
XLSX_BODY = {
    "requestBody": {
        "required": True,
        "content": {workbook.MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}},
    },
}


async def read_xlsx_payload(request: Request) -> bytes:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type not in {workbook.MEDIA_TYPE, "application/octet-stream"}:
        raise ApiError(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "unsupported_workbook",
            "select an XLSX workbook", field="file",
        )
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > workbook.MAX_FILE_BYTES:
            raise ApiError(
                status.HTTP_413_CONTENT_TOO_LARGE, "workbook_too_large",
                "workbook exceeds 5 MiB", field="file",
            )
        content.extend(chunk)
    return bytes(content)


@router.get("/template", response_class=Response, responses=XLSX_RESPONSE)
def get_template(company_id: uuid.UUID, kind: Kind, actor: CurrentActor) -> Response:
    with company_scope(actor, company_id) as (_, access):
        return workbook_file(f"didban-{kind}.xlsx", service.template_for(access, kind))


def _start(
    actor: Actor,
    company_id: uuid.UUID,
    kind: Kind,
    mode: service.Mode,
    filename: str,
    content: bytes,
) -> WorkbookOut:
    with company_scope(actor, company_id) as (session, access):
        return _out(service.start(session, access, kind, mode, filename, content))


@router.post(
    "",
    response_model=WorkbookOut,
    status_code=status.HTTP_202_ACCEPTED,
    openapi_extra=XLSX_BODY,
)
async def upload(
    request: Request,
    company_id: uuid.UUID,
    kind: Kind,
    actor: CurrentActor,
    mode: service.Mode = "standard",
    source_name: SourceName = None,
    filename: FileName = None,
) -> WorkbookOut:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type not in {workbook.MEDIA_TYPE, "application/octet-stream"}:
        raise ApiError(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            "unsupported_workbook",
            "select an XLSX workbook",
            field="file",
        )
    try:
        original_name = unquote(source_name, errors="strict") if source_name else filename
    except UnicodeDecodeError as exc:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_input",
            "invalid workbook filename",
            field="file",
        ) from exc
    if not original_name:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_input",
            "workbook filename is required",
            field="file",
        )
    content = await read_xlsx_payload(request)
    return await run_in_threadpool(
        _start, actor, company_id, kind, mode, original_name, content
    )


@router.get("/{import_id}", response_model=WorkbookOut)
def get_import(
    company_id: uuid.UUID,
    kind: Kind,
    import_id: uuid.UUID,
    actor: CurrentActor,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> WorkbookOut:
    with company_scope(actor, company_id) as (session, access):
        return _out(service.get(session, access, kind, import_id, version=version))


@router.put(
    "/{import_id}/mapping", response_model=WorkbookOut, status_code=status.HTTP_202_ACCEPTED
)
def put_mapping(
    company_id: uuid.UUID,
    kind: Kind,
    import_id: uuid.UUID,
    body: MappingRequest,
    actor: CurrentActor,
) -> WorkbookOut:
    with company_scope(actor, company_id) as (session, access):
        return _out(
            service.revise(
                session,
                access,
                kind,
                import_id,
                expected_version=body.version,
                mapping=workbook.Mapping(body.sheet, body.columns, body.header_row),
            )
        )


@router.post("/{import_id}/confirm", response_model=WorkbookOut)
def confirm_import(
    company_id: uuid.UUID,
    kind: Kind,
    import_id: uuid.UUID,
    body: ConfirmRequest,
    actor: CurrentActor,
) -> WorkbookOut:
    with company_scope(actor, company_id) as (session, access):
        return _out(
            service.confirm(session, access, kind, import_id, expected_version=body.version)
        )


@router.get("/{import_id}/source", response_class=Response, responses=XLSX_RESPONSE)
def get_source(
    company_id: uuid.UUID,
    kind: Kind,
    import_id: uuid.UUID,
    actor: CurrentActor,
) -> Response:
    with company_scope(actor, company_id) as (session, access):
        filename, content = service.download(session, access, kind, import_id)
        return workbook_file(filename, content)
