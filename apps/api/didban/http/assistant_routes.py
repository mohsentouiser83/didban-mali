"""Private company assistant conversations and required answers."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.assistant import batches, pending, service
from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.standard_report_routes import Version
from didban.integrations import model_usage
from didban.reporting.explanations import Explanation
from didban.reporting.studio import Name

router = APIRouter(prefix="/api/companies/{company_id}/assistant", tags=["assistant"])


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
