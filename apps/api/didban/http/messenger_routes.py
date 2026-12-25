"""Authenticated pairing and normalized operations from private bot gateways."""

from __future__ import annotations

import uuid
from functools import partial
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from didban.assistant import batches, intake, pending, service, voice
from didban.http.access_routes import CompanyOut, company_scope
from didban.http.activity_middleware import attribute
from didban.http.assistant_routes import Answer, Approval, Message, TextMessage
from didban.http.assistant_voice_routes import MessageKey, read_audio
from didban.http.invoice_intake_routes import read_invoice_source
from didban.http.security import CurrentActor
from didban.http.standard_report_routes import Version
from didban.integrations import messengers
from didban.persistence.database import transaction
from didban.reporting.explanations import Explanation
from didban.trade.orders import OrderKind

router = APIRouter(prefix="/api/companies/{company_id}/messengers", tags=["messengers"])

GatewayKey = Annotated[str | None, Header(alias="X-Didban-Messenger-Key")]
PrivateChat = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,20}$")]


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chat_type: Literal["private"]
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    chat_id: PrivateChat


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chat_type: Literal["private"]
    chat_id: PrivateChat


class ChannelMessage(Message):
    chat_type: Literal["private"]
    chat_id: PrivateChat


class ChannelAnswer(Answer):
    chat_type: Literal["private"]
    chat_id: PrivateChat


@router.get("/channels")
def channels(company_id: uuid.UUID, actor: CurrentActor) -> list[messengers.Channel]:
    with company_scope(actor, company_id) as (_, access):
        return messengers.available_channels(access)


@router.get("/pairings")
def pairings(company_id: uuid.UUID, actor: CurrentActor) -> list[messengers.Pairing]:
    with company_scope(actor, company_id) as (session, access):
        return messengers.list_pairings(session, access)


@router.post("/{channel}/pairings", status_code=201)
def challenge(
    company_id: uuid.UUID,
    channel: messengers.Channel,
    actor: CurrentActor,
) -> messengers.Challenge:
    with company_scope(actor, company_id) as (session, access):
        return messengers.challenge(session, access, channel)


@router.delete("/pairings/{pairing_id}", status_code=204)
def revoke(company_id: uuid.UUID, pairing_id: uuid.UUID, actor: CurrentActor) -> Response:
    with company_scope(actor, company_id) as (session, access):
        messengers.revoke(session, access, pairing_id)
    return Response(status_code=204)


@router.post("/{channel}/gateway/pair")
def confirm(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    body: Confirm,
    key: GatewayKey = None,
) -> dict[str, uuid.UUID]:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        return {
            "id": messengers.confirm(
                session,
                company_id,
                channel,
                body.token,
                body.chat_id,
                identify=partial(attribute, request),
            )
        }


@router.post("/{channel}/gateway/threads", status_code=201)
def start(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    body: Chat,
    key: GatewayKey = None,
) -> dict[str, uuid.UUID]:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return {"id": service.start(session, access)}


@router.post("/{channel}/gateway/companies")
def company_choices(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    body: Chat,
    key: GatewayKey = None,
) -> list[CompanyOut]:
    messengers.verify_gateway(channel, key)
    with transaction(company_id, consistent_snapshot=True) as session:
        return [
            CompanyOut.model_validate(company)
            for company in messengers.paired_companies(
                session, company_id, channel, body.chat_id, identify=partial(attribute, request)
            )
        ]


@router.post("/{channel}/gateway/threads/{thread_id}/requests")
def submit(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    body: ChannelMessage,
    key: GatewayKey = None,
) -> service.Request:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return service.submit(
            session, access, thread_id, body.request_key, body.intent, channel=channel
        )


@router.post("/{channel}/gateway/threads/{thread_id}/requests/{request_id}/answer")
def answer(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    body: ChannelAnswer,
    key: GatewayKey = None,
) -> service.Request:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return service.clarify(
            session, access, thread_id, request_id, body.version, body.answer, channel=channel
        )


@router.post("/{channel}/gateway/threads/{thread_id}/requests/{request_id}/analysis")
def read_analysis(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    body: Chat,
    source_version: Version | None = None,
    key: GatewayKey = None,
) -> Explanation:
    messengers.verify_gateway(channel, key)
    with transaction(company_id, consistent_snapshot=True) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return service.analysis(session, access, thread_id, request_id, source_version)


class ChannelApproval(Approval):
    chat_type: Literal["private"]
    chat_id: PrivateChat


@router.post("/{channel}/gateway/threads/{thread_id}/requests/{request_id}/post-invoice")
def post_invoice(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    request_id: uuid.UUID,
    body: ChannelApproval,
    key: GatewayKey = None,
) -> service.Result:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return service.post_invoice(
            session,
            access,
            thread_id,
            request_id,
            version=body.version,
            approved_digest=body.digest,
            channel=channel,
        )


class ChannelText(TextMessage):
    chat_type: Literal["private"]
    chat_id: PrivateChat


@router.post("/{channel}/gateway/threads/{thread_id}/text")
def submit_text(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    body: ChannelText,
    key: GatewayKey = None,
) -> service.Request:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return service.submit(
            session,
            access,
            thread_id,
            body.request_key,
            service.text_intent(body.text),
            channel=channel,
            message=body.text,
        )


class ChannelBatch(batches.CreateBatch):
    chat_type: Literal["private"]
    chat_id: PrivateChat


class ChannelBatchAction(Chat):
    command: batches.Action


@router.post("/{channel}/gateway/threads/{thread_id}/batches", status_code=201)
def create_batch(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    body: ChannelBatch,
    key: GatewayKey = None,
) -> batches.Batch:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return batches.create(
            session,
            access,
            thread_id,
            batches.CreateBatch(request_key=body.request_key, items=body.items),
            channel=channel,
        )


@router.post("/{channel}/gateway/threads/{thread_id}/batches/{batch_id}/read")
def read_batch(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    batch_id: uuid.UUID,
    body: Chat,
    key: GatewayKey = None,
) -> batches.Batch:
    messengers.verify_gateway(channel, key)
    with transaction(company_id, consistent_snapshot=True) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return batches.get(session, access, thread_id, batch_id)


@router.post("/{channel}/gateway/threads/{thread_id}/batches/{batch_id}/actions")
def batch_action(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    batch_id: uuid.UUID,
    body: ChannelBatchAction,
    key: GatewayKey = None,
) -> batches.Batch:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return batches.apply(session, access, thread_id, batch_id, body.command, channel=channel)


@router.post("/{channel}/gateway/pending-work")
def pending_work(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    body: Chat,
    key: GatewayKey = None,
) -> list[pending.PendingWork]:
    messengers.verify_gateway(channel, key)
    with transaction(company_id, consistent_snapshot=True) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return pending.list_pending(session, access)


HeaderChat = Annotated[PrivateChat, Header(alias="X-Didban-Chat-Id")]
HeaderChatType = Annotated[Literal["private"], Header(alias="X-Didban-Chat-Type")]


def _start_voice(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    chat_id: str,
    request_key: str,
    media_type: str,
    content: bytes,
) -> voice.VoiceNote:
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, chat_id, identify=partial(attribute, request)
        )
        return voice.start(
            session,
            access,
            thread_id,
            request_key,
            media_type,
            content,
            channel=channel,
            chat_id=chat_id,
        )


@router.post("/{channel}/gateway/threads/{thread_id}/voice", status_code=201)
async def voice_input(
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    request: Request,
    chat_id: HeaderChat,
    chat_type: HeaderChatType,
    request_key: MessageKey,
    key: GatewayKey = None,
) -> voice.VoiceNote:
    messengers.verify_gateway(channel, key)
    media_type, content = await read_audio(request)
    return await run_in_threadpool(
        _start_voice,
        request,
        company_id,
        channel,
        thread_id,
        chat_id,
        request_key,
        media_type,
        content,
    )


@router.post("/{channel}/gateway/threads/{thread_id}/voice/{note_id}/read")
def read_voice(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    body: Chat,
    key: GatewayKey = None,
) -> voice.VoiceNote:
    messengers.verify_gateway(channel, key)
    with transaction(company_id, consistent_snapshot=True) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return voice.get(session, access, thread_id, note_id)


class ChannelVoiceResponse(Chat):
    command: voice.Confirm | voice.Cancel


@router.post("/{channel}/gateway/threads/{thread_id}/voice/{note_id}/respond")
def respond_to_voice(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    thread_id: uuid.UUID,
    note_id: uuid.UUID,
    body: ChannelVoiceResponse,
    key: GatewayKey = None,
) -> voice.VoiceNote:
    messengers.verify_gateway(channel, key)
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return voice.respond(session, access, thread_id, note_id, body.command, channel=channel)


def _start_invoice_source(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    chat_id: str,
    kind: OrderKind,
    media_type: str,
    content: bytes,
) -> intake.Intake:
    with transaction(company_id) as session:
        access = messengers.access_for(
            session, company_id, channel, chat_id, identify=partial(attribute, request)
        )
        return intake.start(
            session, access, kind, media_type, content, channel=channel, chat_id=chat_id
        )


@router.post("/{channel}/gateway/invoice-intake/sources/{kind}", status_code=201)
async def upload_invoice_source(
    company_id: uuid.UUID,
    channel: messengers.Channel,
    kind: OrderKind,
    request: Request,
    chat_id: HeaderChat,
    chat_type: HeaderChatType,
    key: GatewayKey = None,
) -> intake.Intake:
    messengers.verify_gateway(channel, key)
    media_type, content = await read_invoice_source(request)
    return await run_in_threadpool(
        _start_invoice_source,
        request,
        company_id,
        channel,
        chat_id,
        kind,
        media_type,
        content,
    )


@router.post("/{channel}/gateway/invoice-intake/{source_id}/read")
def read_invoice_source_status(
    request: Request,
    company_id: uuid.UUID,
    channel: messengers.Channel,
    source_id: uuid.UUID,
    body: Chat,
    key: GatewayKey = None,
) -> intake.Intake:
    messengers.verify_gateway(channel, key)
    with transaction(company_id, consistent_snapshot=True) as session:
        access = messengers.access_for(
            session, company_id, channel, body.chat_id, identify=partial(attribute, request)
        )
        return intake.get(session, access, source_id)
