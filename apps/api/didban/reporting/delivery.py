"""Scheduled, permission-rechecked delivery of a fixed report's protected link."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, cast

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, authorize_user
from didban.errors import AccessError, ConflictError, NotFoundError
from didban.integrations import mail, messengers, requests
from didban.integrations.contracts import DeliveryProvider, ProviderResult, RequestContext
from didban.integrations.models import ProviderRequest, ProviderRequestEvent
from didban.jobs.outbox import enqueue
from didban.ledger.journal_inputs import digest
from didban.persistence.database import transaction
from didban.persistence.delivery_models import ReportDelivery
from didban.persistence.models import Membership, OutboxMessage, User
from didban.reporting import studio
from didban.settings import get_settings

Channel = Literal["email", "telegram", "bale"]
TOPIC = "reports.deliver"


@dataclass(frozen=True)
class Delivery:
    id: uuid.UUID
    report_id: uuid.UUID
    report_version: int
    recipient_membership_id: uuid.UUID
    channel: str
    scheduled_for: datetime
    status: str
    provider_version: int
    revoked: bool


def _provider(
    session: Session, row: ReportDelivery
) -> tuple[ProviderRequest, ProviderRequestEvent]:
    request = session.get(ProviderRequest, row.provider_request_id)
    if request is None or request.company_id != row.company_id:
        raise RuntimeError("delivery provider request is missing")
    event = session.get(ProviderRequestEvent, (row.company_id, request.id, request.current_version))
    if event is None:
        raise RuntimeError("delivery provider status is missing")
    return request, event


def _view(session: Session, row: ReportDelivery) -> Delivery:
    _, event = _provider(session, row)
    return Delivery(
        row.id,
        row.report_id,
        row.report_version,
        row.recipient_membership_id,
        row.channel,
        row.scheduled_for,
        event.state,
        event.version,
        row.revoked_at is not None,
    )


def _recipient(
    session: Session,
    requester: CompanyAccess,
    recipient_id: uuid.UUID,
    report_id: uuid.UUID,
    version: int,
) -> tuple[User, studio.Saved]:
    member = session.get(Membership, recipient_id)
    if member is None or member.company_id != requester.company_id or not member.is_active:
        raise NotFoundError("delivery recipient not found")
    recipient = authorize_user(
        session,
        user_id=member.user_id,
        company_id=requester.company_id,
        module="reports",
        action="view",
    )
    saved = studio.read(session, recipient, report_id, version=version)
    user = session.get(User, member.user_id)
    if user is None:
        raise NotFoundError("delivery recipient not found")
    return user, saved


def schedule(
    session: Session,
    access: CompanyAccess,
    *,
    report_id: uuid.UUID,
    report_version: int,
    approved_digest: str,
    recipient_id: uuid.UUID,
    channel: Channel,
    request_key: str,
    scheduled_for: datetime | None,
) -> Delivery:
    access.require("reports", "export")
    _recipient(session, access, recipient_id, report_id, report_version)
    report = studio.read(session, access, report_id, version=report_version, export=True)
    if report.digest != approved_digest:
        raise ConflictError("review the exact report being delivered", field_name="digest")
    key = f"report-delivery:{access.company_id}:{access.actor.user_id}:{request_key}"
    session.execute(
        select(text("pg_advisory_xact_lock(hashtextextended(:key, 0))")).params(key=key)
    )
    previous = session.scalar(
        select(ReportDelivery).where(
            ReportDelivery.company_id == access.company_id,
            ReportDelivery.requested_by == access.actor.user_id,
            ReportDelivery.request_key == request_key,
        )
    )
    if previous:
        if (
            previous.report_id != report_id
            or previous.report_version != report_version
            or previous.report_digest != approved_digest
            or previous.recipient_membership_id != recipient_id
            or previous.channel != channel
            or (scheduled_for is not None and previous.scheduled_for != scheduled_for)
        ):
            raise ConflictError("delivery request key is already in use", field_name="request_key")
        return _view(session, previous)

    identifier = uuid.uuid4()
    scheduled = scheduled_for or datetime.now(UTC)
    connection_id = uuid.uuid5(access.company_id, f"report-delivery:{channel}")
    intent = requests.reserve(
        session,
        access,
        family="email" if channel == "email" else "messaging",
        operation="send",
        connection_id=connection_id,
        intent_key=str(identifier),
        payload_digest=digest((report_id, report_version, report.digest, recipient_id, channel)),
        module="reports",
        action="export",
    )
    row = ReportDelivery(
        company_id=access.company_id,
        id=identifier,
        report_id=report_id,
        report_version=report_version,
        report_digest=report.digest,
        recipient_membership_id=recipient_id,
        requested_by=access.actor.user_id,
        request_key=request_key,
        channel=channel,
        scheduled_for=scheduled,
        provider_request_id=intent.context.request_id,
    )
    session.add(row)
    session.flush()
    enqueue(
        session,
        company_id=access.company_id,
        topic=TOPIC,
        request_key=str(row.id),
        payload={"id": str(row.id)},
        available_at=scheduled,
    )
    return _view(session, row)


def get(
    session: Session,
    access: CompanyAccess,
    delivery_id: uuid.UUID,
    *,
    revoke: bool = False,
) -> Delivery:
    access.require("reports", "export")
    row = session.get(ReportDelivery, (access.company_id, delivery_id), with_for_update=revoke)
    if row is None or row.requested_by != access.actor.user_id:
        raise NotFoundError("report delivery not found")
    studio.read(session, access, row.report_id, version=row.report_version, export=True)
    if revoke:
        _, event = _provider(session, row)
        if event.state in {"in_flight", "accepted", "inquiry_required"}:
            raise ConflictError("the provider has begun delivery")
        row.revoked_at = row.revoked_at or datetime.now(UTC)
    return _view(session, row)


def retry(
    session: Session, access: CompanyAccess, delivery_id: uuid.UUID, version: int
) -> Delivery:
    get(session, access, delivery_id)
    row = session.get(ReportDelivery, (access.company_id, delivery_id), with_for_update=True)
    if row is None:
        raise NotFoundError("report delivery not found")
    saved = _view(session, row)
    if (
        saved.revoked
        or saved.provider_version != version
        or saved.status
        not in {
            "retryable",
            "renewal_required",
        }
    ):
        raise ConflictError("review the current delivery state", field_name="version")
    pending = session.scalar(
        select(OutboxMessage.id)
        .where(
            OutboxMessage.company_id == access.company_id,
            OutboxMessage.topic == TOPIC,
            OutboxMessage.payload["id"].astext == str(delivery_id),
            OutboxMessage.status.in_(("pending", "processing")),
        )
        .limit(1)
    )
    if pending is not None:
        return saved
    enqueue(
        session,
        company_id=access.company_id,
        topic=TOPIC,
        request_key=f"{delivery_id}:{version}",
        payload={"id": str(delivery_id)},
    )
    return saved


def _message(session: Session, access: CompanyAccess, row: ReportDelivery) -> bytes:
    studio.read(session, access, row.report_id, version=row.report_version, export=True)
    user, report = _recipient(
        session, access, row.recipient_membership_id, row.report_id, row.report_version
    )
    recipient = (
        user.email
        if row.channel == "email"
        else messengers.chat_for(session, row.company_id, user.id, row.channel)
    )
    origin = get_settings().web_origin.rstrip("/")
    base = f"/api/companies/{row.company_id}/report-studio/{row.report_id}"
    path = f"{base}/versions/{row.report_version}"
    return json.dumps(
        {"recipient": recipient, "title": report.definition.title, "link": origin + path},
        ensure_ascii=False,
    ).encode()


def process(
    company_id: uuid.UUID,
    delivery_id: uuid.UUID,
    *,
    provider: DeliveryProvider | None,
) -> str:
    """Commit intent before I/O, and treat an abandoned attempt as unknown."""
    with transaction(company_id) as session:
        row = session.get(ReportDelivery, (company_id, delivery_id), with_for_update=True)
        if row is None or row.revoked_at is not None:
            return "revoked"
        request, event = _provider(session, row)
        context = RequestContext(
            company_id, request.connection_id, request.id, request.payload_digest
        )
        if event.state == "in_flight":
            requests.finish_attempt(
                session,
                context,
                expected_version=event.version,
                result=ProviderResult("inquiry_required", "worker_interrupted"),
            )
            return "inquiry_required"
        if event.state == "renewal_required" and provider is None:
            return event.state
        if event.state not in {"queued", "retryable", "renewal_required"}:
            return event.state
        try:
            access = authorize_user(
                session,
                user_id=row.requested_by,
                company_id=company_id,
                module="reports",
                action="export",
            )
            message = _message(session, access, row) if provider is not None else b""
            work = requests.begin_attempt(
                session,
                context,
                expected_version=event.version,
                renewed=provider is not None,
            )
        except AccessError:
            row.revoked_at = datetime.now(UTC)
            return "revoked"

    if provider is None:
        result = ProviderResult("renewal_required", "provider_unconfigured")
    else:
        try:
            result = provider.send(work.context, message)
        except Exception:
            result = ProviderResult("inquiry_required", "transport_outcome_unknown")
    with transaction(company_id) as session:
        return requests.finish_attempt(
            session,
            work.context,
            expected_version=work.version,
            result=result,
        ).state


def provider_for(channel: Channel) -> DeliveryProvider | None:
    """Deployment supplies an authorized transport; no service is enabled by default."""
    return mail.configured(get_settings()) if channel == "email" else messengers.configured(channel)


def dispatch(company_id: uuid.UUID, payload: dict) -> str:
    delivery_id = uuid.UUID(payload["id"])
    with transaction(company_id) as session:
        row = session.get(ReportDelivery, (company_id, delivery_id))
        channel = cast(Channel, row.channel) if row is not None else None
    return process(company_id, delivery_id, provider=provider_for(channel) if channel else None)
