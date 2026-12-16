"""Private voice-note upload and transcript review for the assistant."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Request, Response, status
from starlette.concurrency import run_in_threadpool

from didban.assistant import voice
from didban.http.access_routes import company_scope
from didban.http.errors import ApiError
from didban.http.security import CurrentActor
from didban.reporting.studio import Name

router = APIRouter(
    prefix="/api/companies/{company_id}/assistant/threads/{thread_id}/voice",
    tags=["assistant voice"],
)
MessageKey = Annotated[Name, Header(alias="Idempotency-Key")]


async def read_audio(request: Request) -> tuple[str, bytes]:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > voice.MAX_BYTES:
            raise ApiError(
                status.HTTP_413_CONTENT_TOO_LARGE,
                "voice_too_large",
                "voice source exceeds 5 MiB",
                field="audio",
            )
        content.extend(chunk)
    return media_type, bytes(content)


def _start(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
    request_key: str,
    media_type: str,
    content: bytes,
) -> voice.VoiceNote:
    with company_scope(actor, company_id) as (session, access):
        return voice.start(session, access, thread_id, request_key, media_type, content)


@router.post("", status_code=201)
async def upload(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
    request_key: MessageKey,
    request: Request,
) -> voice.VoiceNote:
    media_type, content = await read_audio(request)
    return await run_in_threadpool(
        _start, company_id, thread_id, actor, request_key, media_type, content
    )


@router.get("")
def list_notes(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    actor: CurrentActor,
) -> list[voice.VoiceNote]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return voice.list_notes(session, access, thread_id)


@router.get("/{note_id}")
def get(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    actor: CurrentActor,
) -> voice.VoiceNote:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return voice.get(session, access, thread_id, note_id)


@router.get("/{note_id}/source", response_class=Response)
def source(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    actor: CurrentActor,
) -> Response:
    with company_scope(actor, company_id) as (session, access):
        media_type, extension, content = voice.download(session, access, thread_id, note_id)
    return Response(
        content,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'attachment; filename="assistant-voice.{extension}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


@router.post("/{note_id}/confirm")
def confirm(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    actor: CurrentActor,
    body: voice.Confirm,
) -> voice.VoiceNote:
    with company_scope(actor, company_id) as (session, access):
        return voice.respond(session, access, thread_id, note_id, body)


@router.post("/{note_id}/cancel")
def cancel(
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    actor: CurrentActor,
    body: voice.Cancel,
) -> voice.VoiceNote:
    with company_scope(actor, company_id) as (session, access):
        return voice.respond(session, access, thread_id, note_id, body)
