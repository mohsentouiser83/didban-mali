"""Private voice evidence, durable transcription, and explicit intent review."""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from didban import storage
from didban.access.service import CompanyAccess, authorize_user
from didban.assistant import service
from didban.errors import (
    AccessError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
)
from didban.integrations import messengers, model_usage, requests
from didban.integrations.contracts import ModelProvider, ProviderResult, RequestContext
from didban.integrations.models import ProviderRequest, ProviderRequestEvent
from didban.jobs.outbox import enqueue
from didban.ledger.journal_inputs import digest
from didban.persistence.assistant_models import (
    AssistantRequest,
    AssistantRequestEvent,
    AssistantThread,
)
from didban.persistence.database import transaction

TOPIC = "assistant.voice_transcribe"
POLICY = "assistant_voice_fa_v1"
MAX_BYTES = 5 * 1024 * 1024
MAX_MODEL_BYTES = 4096
VoiceStatus = Literal["queued", "review", "model_unavailable", "forwarded", "cancelled"]
Transcript = Annotated[str, Field(min_length=1, max_length=500)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_EXTENSIONS = {"audio/ogg": "ogg", "audio/webm": "webm", "audio/wav": "wav", "audio/mp4": "m4a"}


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Transcription(_Input):
    transcript: Transcript


class Confirm(_Input):
    version: int = Field(ge=1)
    digest: Digest
    transcript: Transcript
    intent: service.Intent | None = None


class Cancel(_Input):
    version: int = Field(ge=1)
    digest: Digest


class _State(_Input):
    operation: Literal["voice_note"] = service.VOICE_OPERATION
    storage_key: str
    sha256: str
    media_type: str
    size_bytes: int
    source_channel: service.Channel
    chat_id: str | None = None
    status: VoiceStatus = "queued"
    transcript: str | None = None
    reviewed_transcript: str | None = None
    model_version: str | None = None
    reason: str | None = None
    command_digest: str | None = None
    linked_request_id: uuid.UUID | None = None


@dataclass(frozen=True)
class VoiceNote:
    id: uuid.UUID
    thread_id: uuid.UUID
    version: int
    digest: str
    status: VoiceStatus
    source_channel: service.Channel
    media_type: str
    audio_sha256: str
    transcript: str | None
    reviewed_transcript: str | None
    model_version: str | None
    reason: str | None
    linked_request_id: uuid.UUID | None
    path: str
    continuation_path: str
    policy_version: str = POLICY


@dataclass(frozen=True)
class _Attempt:
    context: RequestContext
    version: int
    state: _State


def _check_audio(media_type: str, content: bytes) -> None:
    signatures = {
        "audio/ogg": content.startswith(b"OggS") and b"OpusHead" in content[:4096],
        "audio/webm": content.startswith(b"\x1a\x45\xdf\xa3"),
        "audio/wav": content.startswith(b"RIFF") and content[8:12] == b"WAVE",
        "audio/mp4": content[4:8] == b"ftyp",
    }
    if len(content) > MAX_BYTES or not signatures.get(media_type):
        raise InvalidInputError("provide a supported voice recording", field_name="audio")


def _event(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
) -> AssistantRequestEvent:
    rows = service.latest_events(session, access, thread_id, note_id)
    if not rows or rows[0].intent["operation"] != service.VOICE_OPERATION:
        raise NotFoundError("assistant voice note not found")
    return rows[0]


def _digest(event: AssistantRequestEvent) -> str:
    return digest((event.request_id, event.version, event.intent))


def _view(event: AssistantRequestEvent) -> VoiceNote:
    state = _State.model_validate(event.intent)
    base = f"/api/companies/{event.company_id}/assistant/threads/{event.thread_id}"
    return VoiceNote(
        id=event.request_id,
        thread_id=event.thread_id,
        version=event.version,
        digest=_digest(event),
        status=state.status,
        source_channel=state.source_channel,
        media_type=state.media_type,
        audio_sha256=state.sha256,
        transcript=state.transcript,
        reviewed_transcript=state.reviewed_transcript,
        model_version=state.model_version,
        reason=state.reason,
        linked_request_id=state.linked_request_id,
        path=f"{base}/voice/{event.request_id}",
        continuation_path=f"/companies/{event.company_id}?assistant_thread={event.thread_id}",
    )


def _save(
    session: Session,
    *,
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    version: int,
    state: _State,
    channel: service.Channel,
) -> AssistantRequestEvent:
    done = state.status in {"forwarded", "cancelled"}
    event = AssistantRequestEvent(
        company_id=company_id,
        thread_id=thread_id,
        request_id=note_id,
        version=version,
        intent=state.model_dump(mode="json"),
        channel=channel,
        status="completed" if done else "waiting",
        result={"voice_status": state.status} if done else None,
    )
    session.add(event)
    session.flush()
    return event


def start(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    request_key: str,
    media_type: str,
    content: bytes,
    *,
    channel: service.Channel = "application",
    chat_id: str | None = None,
) -> VoiceNote:
    service.lock_thread(session, access, thread_id)
    access.require("reports", "view")
    _check_audio(media_type, content)
    evidence_sha = hashlib.sha256(content).hexdigest()
    token = digest((service.VOICE_OPERATION, media_type, evidence_sha))
    prior = session.scalar(
        select(AssistantRequest).where(
            AssistantRequest.company_id == access.company_id,
            AssistantRequest.thread_id == thread_id,
            AssistantRequest.request_key == request_key,
        )
    )
    if prior is not None:
        if prior.request_digest != token:
            raise ConflictError("assistant request key is already in use", field_name="request_key")
        return _view(_event(session, access, thread_id, prior.id))
    if any(item.status == "waiting" for item in service.latest_events(session, access, thread_id)):
        raise ConflictError("review or resolve the current assistant request first")
    stored = storage.put(access.company_id, "assistant-voice", content)
    note_id = uuid.uuid4()
    session.add(
        AssistantRequest(
            company_id=access.company_id,
            thread_id=thread_id,
            id=note_id,
            request_key=request_key,
            request_digest=token,
        )
    )
    session.flush()
    event = _save(
        session,
        company_id=access.company_id,
        thread_id=thread_id,
        note_id=note_id,
        version=1,
        state=_State(
            storage_key=stored.key,
            sha256=stored.sha256,
            size_bytes=stored.size,
            media_type=media_type,
            source_channel=channel,
            chat_id=chat_id,
        ),
        channel=channel,
    )
    work = requests.reserve(
        session,
        access,
        family="ai",
        operation="infer",
        connection_id=uuid.uuid5(access.company_id, "assistant-transcription"),
        intent_key=str(note_id),
        payload_digest=digest((POLICY, evidence_sha, media_type)),
        module="reports",
        action="view",
    )
    enqueue(
        session,
        company_id=access.company_id,
        topic=TOPIC,
        request_key=str(note_id),
        payload={
            "thread_id": str(thread_id),
            "note_id": str(note_id),
            "provider_id": str(work.context.request_id),
        },
    )
    return _view(event)


def get(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
) -> VoiceNote:
    service.require_thread(session, access, thread_id)
    access.require("reports", "view")
    return _view(_event(session, access, thread_id, note_id))


def list_notes(session: Session, access: CompanyAccess, thread_id: uuid.UUID) -> list[VoiceNote]:
    service.require_thread(session, access, thread_id)
    access.require("reports", "view")
    return [
        _view(row)
        for row in sorted(
            service.latest_events(session, access, thread_id),
            key=lambda item: item.created_at,
        )
        if row.intent["operation"] == service.VOICE_OPERATION
    ]


def download(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
) -> tuple[str, str, bytes]:
    service.require_thread(session, access, thread_id)
    access.require("reports", "view")
    state = _State.model_validate(_event(session, access, thread_id, note_id).intent)
    return (
        state.media_type,
        _EXTENSIONS[state.media_type],
        storage.read(state.storage_key, state.sha256),
    )


def respond(
    session: Session,
    access: CompanyAccess,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    body: Confirm | Cancel,
    *,
    channel: service.Channel = "application",
) -> VoiceNote:
    service.lock_thread(session, access, thread_id)
    access.require("reports", "view")
    current = _event(session, access, thread_id, note_id)
    state = _State.model_validate(current.intent)
    command_digest = digest((type(body).__name__, body.model_dump(mode="json")))
    if state.command_digest == command_digest:
        return _view(current)
    if body.version != current.version or body.digest != _digest(current):
        raise ConflictError("review the exact voice note version", field_name="version")
    if state.status in {"forwarded", "cancelled"}:
        raise ConflictError("the voice note has already been resolved")
    intent = None
    if isinstance(body, Confirm):
        if state.status == "queued":
            raise ConflictError("wait for the voice note to be ready for review")
        if not body.transcript.strip():
            raise InvalidInputError("provide a reviewed transcript", field_name="transcript")
        intent = body.intent or service.text_intent(body.transcript)
        state.reviewed_transcript = body.transcript
        state.linked_request_id = uuid.uuid4()
        state.status = "forwarded"
    else:
        state.status = "cancelled"
    state.command_digest = command_digest
    saved = _save(
        session,
        company_id=access.company_id,
        thread_id=thread_id,
        note_id=note_id,
        version=current.version + 1,
        state=state,
        channel=channel,
    )
    if intent is not None:
        linked = service.submit(
            session,
            access,
            thread_id,
            f"voice:{note_id}",
            intent,
            channel=channel,
            reserved_request_id=state.linked_request_id,
            message=state.reviewed_transcript,
        )
        if linked.id != state.linked_request_id:
            raise ConflictError("the linked voice request key is already in use")
    return _view(saved)


def _worker_access(
    session: Session,
    company_id: uuid.UUID,
    owner: uuid.UUID,
    state: _State,
) -> CompanyAccess:
    if state.source_channel != "application" and state.chat_id is not None:
        access = messengers.access_for(session, company_id, state.source_channel, state.chat_id)
        if access.actor.user_id != owner:
            raise PermissionDeniedError("voice channel access revoked")
        return access
    return authorize_user(
        session, user_id=owner, company_id=company_id, module="reports", action="view"
    )


def _worker_event(
    session: Session,
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
) -> tuple[AssistantThread, AssistantRequestEvent] | None:
    key = f"assistant:{company_id}:{thread_id}"
    service.lock_thread_key(session, key)
    thread = session.get(AssistantThread, (company_id, thread_id))
    row = session.scalar(
        select(AssistantRequestEvent)
        .where(
            AssistantRequestEvent.company_id == company_id,
            AssistantRequestEvent.thread_id == thread_id,
            AssistantRequestEvent.request_id == note_id,
        )
        .order_by(AssistantRequestEvent.version.desc())
        .limit(1)
    )
    if thread is None or row is None or row.intent["operation"] != service.VOICE_OPERATION:
        return None
    return thread, row


def _mark(
    session: Session,
    row: AssistantRequestEvent,
    state: _State,
    *,
    reason: str | None,
) -> str:
    state.reason = reason
    state.status = "model_unavailable" if reason else "review"
    _save(
        session,
        company_id=row.company_id,
        thread_id=row.thread_id,
        note_id=row.request_id,
        version=row.version + 1,
        state=state,
        channel=state.source_channel,
    )
    return "accepted" if reason is None else reason


def _prepare(  # noqa: PLR0911 - each provider status has an explicit terminal outcome
    company_id: uuid.UUID,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    provider_id: uuid.UUID,
    provider_available: bool,
) -> _Attempt | str:
    with transaction(company_id) as session:
        found = _worker_event(session, company_id, thread_id, note_id)
        if found is None:
            return "source_unavailable"
        thread, row = found
        state = _State.model_validate(row.intent)
        if state.status != "queued":
            return (
                "accepted"
                if state.status in {"review", "forwarded", "cancelled"}
                else (state.reason or state.status)
            )
        provider_request = session.get(ProviderRequest, provider_id)
        if (
            provider_request is None
            or provider_request.company_id != company_id
            or provider_request.requested_by != thread.owner_id
            or provider_request.intent_key != str(note_id)
            or provider_request.payload_digest != digest((POLICY, state.sha256, state.media_type))
        ):
            return _mark(session, row, state, reason="request_mismatch")
        event = session.get(
            ProviderRequestEvent, (company_id, provider_id, provider_request.current_version)
        )
        if event is None:
            return _mark(session, row, state, reason="request_unavailable")
        context = RequestContext(
            company_id, provider_request.connection_id, provider_id, provider_request.payload_digest
        )
        if event.state == "in_flight":
            requests.finish_attempt(
                session,
                context,
                expected_version=event.version,
                result=ProviderResult("inquiry_required", "worker_interrupted"),
            )
            return _mark(session, row, state, reason="worker_interrupted")
        try:
            _worker_access(session, company_id, thread.owner_id, state)
            started = requests.begin_attempt(
                session,
                context,
                expected_version=event.version,
                meter_model_call=provider_available,
            )
        except AccessError:
            return _mark(session, row, state, reason="access_revoked")
        if started.state == "rejected":
            return _mark(session, row, state, reason=model_usage.LIMIT_REASON)
        if not provider_available:
            requests.finish_attempt(
                session,
                context,
                expected_version=started.version,
                result=ProviderResult("renewal_required", "model_unconfigured"),
            )
            return _mark(session, row, state, reason="model_unconfigured")
        return _Attempt(context, started.version, state)


def _transcribe(
    provider: ModelProvider, attempt: _Attempt
) -> tuple[ProviderResult, str | None, str | None]:
    try:
        audio = storage.read(attempt.state.storage_key, attempt.state.sha256)
        response = provider.infer(
            attempt.context,
            json.dumps(
                {
                    "task": POLICY,
                    "media_type": attempt.state.media_type,
                    "sha256": attempt.state.sha256,
                    "audio_base64": base64.b64encode(audio).decode(),
                    "response_schema": _Transcription.model_json_schema(),
                }
            ).encode(),
        )
        if response.result.outcome != "accepted":
            return response.result, None, None
        if (
            response.content is None
            or len(response.content) > MAX_MODEL_BYTES
            or not response.model_version
        ):
            raise ValueError("invalid transcription output")
        text = _Transcription.model_validate_json(response.content).transcript.strip()
        if not text:
            raise ValueError("empty transcription")
        return response.result, text, response.model_version[:160]
    except ValueError:
        return ProviderResult("rejected", "invalid_transcription"), None, None
    except Exception:
        return ProviderResult("inquiry_required", "transcription_outcome_unknown"), None, None


def process(  # noqa: PLR0911 - each result must preserve the corresponding provider state
    company_id: uuid.UUID,
    payload: dict,
    *,
    provider: ModelProvider | None = None,
    final_attempt: bool = True,
) -> str:
    thread_id = uuid.UUID(payload["thread_id"])
    note_id = uuid.UUID(payload["note_id"])
    work = _prepare(
        company_id, thread_id, note_id, uuid.UUID(payload["provider_id"]), provider is not None
    )
    if isinstance(work, str):
        return work
    if provider is None:
        raise RuntimeError("an attempted transcription requires a model provider")
    result, transcript, model_version = _transcribe(provider, work)
    with transaction(company_id) as session:
        found = _worker_event(session, company_id, thread_id, note_id)
        if found is None:
            return "source_unavailable"
        thread, row = found
        state = _State.model_validate(row.intent)
        if state.status not in {"queued", "cancelled"}:
            return state.reason or state.status
        requests.finish_attempt(session, work.context, expected_version=work.version, result=result)
        if state.status == "cancelled":
            return "accepted"
        try:
            _worker_access(session, company_id, thread.owner_id, state)
        except AccessError:
            return _mark(session, row, state, reason="access_revoked")
        if result.outcome == "retryable" and not final_attempt:
            return "retryable"
        state.transcript = transcript
        state.model_version = model_version
        return _mark(
            session,
            row,
            state,
            reason=(result.reason or result.outcome) if transcript is None else None,
        )
