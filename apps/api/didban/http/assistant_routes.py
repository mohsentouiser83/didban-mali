"""Private company assistant conversations and required answers."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any
from urllib.parse import quote, unquote

from fastapi import APIRouter, Header, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from didban.assistant import batches, pending, service
from didban.http.access_routes import company_scope
from didban.http.errors import ApiError
from didban.http.security import CurrentActor
from didban.http.standard_report_routes import Version
from didban.integrations import model_usage
from didban.reporting.explanations import Explanation
from didban.reporting.studio import Name

router = APIRouter(prefix="/api/companies/{company_id}/assistant", tags=["assistant"])
_BINARY_CONTENT = {
    "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
}


@router.get("/model-usage")
def read_model_usage(
    company_id: uuid.UUID,
    actor: CurrentActor,
    utc_day: date | None = None,
) -> model_usage.DailyUsage:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return model_usage.daily(session, access, utc_day)


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: Name
    intent: service.Intent


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    answer: dict[str, Any]


@router.get("/threads")
def list_threads(company_id: uuid.UUID, actor: CurrentActor) -> list[uuid.UUID]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return service.threads(session, access)


@router.post("/threads", status_code=201)
def start(company_id: uuid.UUID, actor: CurrentActor) -> dict[str, uuid.UUID]:
    with company_scope(actor, company_id) as (session, access):
        return {"id": service.start(session, access)}


@router.get("/threads/{thread_id}")
def history(
    company_id: uuid.UUID, thread_id: uuid.UUID, actor: CurrentActor
) -> list[service.Request]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return service.history(session, access, thread_id)


@router.post(
    "/threads/{thread_id}/attachments",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": _BINARY_CONTENT,
        },
    },
)
async def upload_attachment(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
    request: Request,
    request_key: Annotated[Name, Header(alias="Idempotency-Key")],
    filename: Annotated[
        str, Header(
            alias="X-Didban-Source-Name", min_length=1, max_length=service.MAX_FILENAME_BYTES * 3
        )
    ],
) -> service.Request:
    try:
        name = unquote(filename, errors="strict")
    except UnicodeDecodeError as exc:
        raise ApiError(422, "invalid_input", "invalid attachment filename", field="file") from exc
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > service.MAX_ATTACHMENT_BYTES:
            raise ApiError(
                status.HTTP_413_CONTENT_TOO_LARGE,
                "attachment_too_large",
                "attachment exceeds 5 MiB",
                field="file",
            )
        content.extend(chunk)
    return await run_in_threadpool(
        _attach, company_id, thread_id, actor, request_key, name, bytes(content)
    )


def _attach(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
    request_key: str,
    filename: str,
    content: bytes,
) -> service.Request:
    with company_scope(actor, company_id) as (session, access):
        return service.attach(session, access, thread_id, request_key, filename, content)


@router.get(
    "/threads/{thread_id}/attachments/{attachment_id}",
    response_class=Response,
    responses={200: {"content": _BINARY_CONTENT}},
)
def download_attachment(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    attachment_id: uuid.UUID,
    actor: CurrentActor,
) -> Response:
    with company_scope(actor, company_id) as (session, access):
        name, content = service.download_attachment(session, access, thread_id, attachment_id)
    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


@router.post("/threads/{thread_id}/requests")
def submit(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
    body: Message,
) -> service.Request:
    with company_scope(actor, company_id) as (session, access):
        return service.submit(session, access, thread_id, body.request_key, body.intent)


@router.post("/threads/{thread_id}/requests/{request_id}/answer")
def answer(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    actor: CurrentActor,
    body: Answer,
) -> service.Request:
    with company_scope(actor, company_id) as (session, access):
        return service.clarify(session, access, thread_id, request_id, body.version, body.answer)


@router.get("/threads/{thread_id}/requests/{request_id}/analysis")
def read_analysis(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    actor: CurrentActor,
    source_version: Version | None = None,
) -> Explanation:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return service.analysis(session, access, thread_id, request_id, source_version)


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


@router.post("/threads/{thread_id}/requests/{request_id}/post-invoice")
def post_invoice(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    actor: CurrentActor,
    body: Approval,
) -> service.Result:
    with company_scope(actor, company_id) as (session, access):
        return service.post_invoice(
            session,
            access,
            thread_id,
            request_id,
            version=body.version,
            approved_digest=body.digest,
        )


class TextMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: Name
    text: str = Field(min_length=1, max_length=500)


@router.post("/threads/{thread_id}/text")
def submit_text(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
    body: TextMessage,
) -> service.Request:
    with company_scope(actor, company_id) as (session, access):
        return service.submit(
            session,
            access,
            thread_id,
            body.request_key,
            service.text_intent(body.text),
            message=body.text,
        )


@router.post("/threads/{thread_id}/batches", status_code=201)
def create_batch(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
    body: batches.CreateBatch,
) -> batches.Batch:
    with company_scope(actor, company_id) as (session, access):
        return batches.create(session, access, thread_id, body)


@router.get("/threads/{thread_id}/batches")
def list_batches(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
) -> list[batches.Batch]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return batches.list_batches(session, access, thread_id)


@router.get("/threads/{thread_id}/batches/{batch_id}")
def get_batch(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    batch_id: uuid.UUID,
    actor: CurrentActor,
) -> batches.Batch:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return batches.get(session, access, thread_id, batch_id)


@router.post("/threads/{thread_id}/batches/{batch_id}/actions")
def batch_action(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    batch_id: uuid.UUID,
    actor: CurrentActor,
    body: batches.Action,
) -> batches.Batch:
    with company_scope(actor, company_id) as (session, access):
        return batches.apply(session, access, thread_id, batch_id, body)


@router.get("/pending-work")
def pending_work(
    company_id: uuid.UUID,
    actor: CurrentActor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[pending.PendingWork]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return pending.list_pending(session, access, offset=offset, limit=limit)
