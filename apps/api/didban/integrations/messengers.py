"""Authorized private Telegram and Bale routes, using one-time account pairing."""

from __future__ import annotations

import json
import re
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http import HTTPStatus
from typing import Literal
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, CompanySummary, authorize_user, list_companies
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.integrations.contracts import ProviderResult, RequestContext
from didban.integrations.http_transport import NoRedirect
from didban.persistence.database import set_company_scope
from didban.persistence.messenger_models import MessengerPairing
from didban.settings import get_settings

Channel = Literal["telegram", "bale"]
_HOSTS = {"telegram": "api.telegram.org", "bale": "tapi.bale.ai"}
_CHAT = re.compile(r"[1-9][0-9]{0,20}")
_TOKEN = re.compile(r"[A-Za-z0-9:_-]{16,160}")
_MAX_RESPONSE = 65_536
_MIN_GATEWAY_KEY = 32


@dataclass(frozen=True)
class Challenge:
    id: uuid.UUID
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class Pairing:
    id: uuid.UUID
    channel: str
    expires_at: datetime
    confirmed_at: datetime | None
    revoked_at: datetime | None


def list_pairings(session: Session, access: CompanyAccess) -> list[Pairing]:
    if access.membership_id is None:
        raise PermissionDeniedError("messenger pairing requires company membership")
    rows = session.scalars(
        select(MessengerPairing).where(
            MessengerPairing.company_id == access.company_id,
            MessengerPairing.user_id == access.actor.user_id,
        ).order_by(MessengerPairing.expires_at.desc())
    )
    return [
        Pairing(row.id, row.channel, row.expires_at, row.confirmed_at, row.revoked_at)
        for row in rows
    ]


def _lock(session: Session, company_id: uuid.UUID, channel: Channel) -> None:
    key = f"messenger:{company_id}:{channel}"
    session.execute(
        select(text("pg_advisory_xact_lock(hashtextextended(:key, 0))")).params(key=key)
    )


def _digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def available_channels(access: CompanyAccess) -> list[Channel]:
    if access.membership_id is None:
        raise PermissionDeniedError("messenger pairing requires company membership")
    settings = get_settings()
    return [
        channel for channel, secret in (
            ("telegram", settings.telegram_gateway_key),
            ("bale", settings.bale_gateway_key),
        ) if secret and len(secret.get_secret_value()) >= _MIN_GATEWAY_KEY
    ]


def challenge(session: Session, access: CompanyAccess, channel: Channel) -> Challenge:
    if channel not in available_channels(access):
        raise PermissionDeniedError("messenger gateway is unavailable")
    _lock(session, access.company_id, channel)
    now = datetime.now(UTC)
    for row in session.scalars(
        select(MessengerPairing).where(
            MessengerPairing.company_id == access.company_id,
            MessengerPairing.channel == channel,
            MessengerPairing.user_id == access.actor.user_id,
            MessengerPairing.confirmed_at.is_(None),
            MessengerPairing.revoked_at.is_(None),
        )
    ):
        row.revoked_at = now
    token = secrets.token_urlsafe(32)
    row = MessengerPairing(
        company_id=access.company_id,
        id=uuid.uuid4(),
        user_id=access.actor.user_id,
        channel=channel,
        challenge_digest=_digest(token),
        expires_at=now + timedelta(minutes=10),
    )
    session.add(row)
    return Challenge(row.id, token, row.expires_at)


def confirm(
    session: Session,
    company_id: uuid.UUID,
    channel: Channel,
    token: str,
    chat_id: str,
    *,
    identify: Callable[[uuid.UUID], None] | None = None,
) -> uuid.UUID:
    if not _CHAT.fullmatch(chat_id):
        raise InvalidInputError("pairing requires a private chat", field_name="chat_id")
    _lock(session, company_id, channel)
    row = session.scalar(
        select(MessengerPairing).where(
            MessengerPairing.company_id == company_id,
            MessengerPairing.channel == channel,
            MessengerPairing.challenge_digest == _digest(token),
            MessengerPairing.revoked_at.is_(None),
        )
    )
    now = datetime.now(UTC)
    if row is None or row.expires_at < now:
        raise NotFoundError("pairing challenge expired or invalid")
    if identify is not None:
        identify(row.user_id)
    access = authorize_user(
        session, user_id=row.user_id, company_id=company_id, module="reports", action="view"
    )
    if access.membership_id is None:
        raise PermissionDeniedError("messenger pairing requires company membership")
    if row.confirmed_at is not None:
        if row.chat_id == chat_id:
            return row.id
        raise ConflictError("pairing challenge already used")
    active = list(
        session.scalars(
            select(MessengerPairing).where(
                MessengerPairing.company_id == company_id,
                MessengerPairing.channel == channel,
                MessengerPairing.confirmed_at.is_not(None),
                MessengerPairing.revoked_at.is_(None),
                (MessengerPairing.user_id == row.user_id) | (MessengerPairing.chat_id == chat_id),
            )
        )
    )
    if any(item.user_id != row.user_id for item in active):
        raise ConflictError("this private chat is already linked")
    for item in active:
        item.revoked_at = now
    session.flush()
    row.chat_id = chat_id
    row.confirmed_at = now
    return row.id


def revoke(session: Session, access: CompanyAccess, pairing_id: uuid.UUID) -> None:
    row = session.get(MessengerPairing, (access.company_id, pairing_id), with_for_update=True)
    if row is None or row.user_id != access.actor.user_id:
        raise NotFoundError("messenger pairing not found")
    row.revoked_at = row.revoked_at or datetime.now(UTC)


def chat_for(session: Session, company_id: uuid.UUID, user_id: uuid.UUID, channel: str) -> str:
    chat = session.scalar(
        select(MessengerPairing.chat_id).where(
            MessengerPairing.company_id == company_id,
            MessengerPairing.user_id == user_id,
            MessengerPairing.channel == channel,
            MessengerPairing.revoked_at.is_(None),
            MessengerPairing.confirmed_at.is_not(None),
        )
    )
    if chat is None:
        raise NotFoundError("recipient channel pairing unavailable")
    return chat


def access_for(
    session: Session,
    company_id: uuid.UUID,
    channel: Channel,
    chat_id: str,
    *,
    identify: Callable[[uuid.UUID], None] | None = None,
) -> CompanyAccess:
    user_id = session.scalar(
        select(MessengerPairing.user_id).where(
            MessengerPairing.company_id == company_id,
            MessengerPairing.chat_id == chat_id,
            MessengerPairing.channel == channel,
            MessengerPairing.revoked_at.is_(None),
            MessengerPairing.confirmed_at.is_not(None),
        )
    )
    if user_id is None:
        raise NotFoundError("messenger pairing not found")
    if identify is not None:
        identify(user_id)
    access = authorize_user(
        session, user_id=user_id, company_id=company_id, module="reports", action="view"
    )
    if access.membership_id is None:
        raise NotFoundError("messenger pairing not found")
    return access


def paired_companies(
    session: Session,
    anchor_id: uuid.UUID,
    channel: Channel,
    chat_id: str,
    *,
    identify: Callable[[uuid.UUID], None] | None = None,
) -> list[CompanySummary]:
    """Offer other active company pairings for the same linked application identity."""
    origin = access_for(session, anchor_id, channel, chat_id, identify=identify)
    available = []
    try:
        for company in list_companies(session, origin.actor):
            if not company.is_member:
                continue
            set_company_scope(session, company.company_id)
            try:
                linked = access_for(session, company.company_id, channel, chat_id)
            except (NotFoundError, PermissionDeniedError):
                continue
            if linked.actor.user_id == origin.actor.user_id:
                available.append(company)
    finally:
        set_company_scope(session, anchor_id)
    return available


def verify_gateway(channel: Channel, supplied: str | None) -> None:
    settings = get_settings()
    secret = settings.telegram_gateway_key if channel == "telegram" else settings.bale_gateway_key
    expected = secret.get_secret_value() if secret else ""
    if (
        len(expected) < _MIN_GATEWAY_KEY
        or supplied is None
        or not secrets.compare_digest(
            expected.encode(),
            supplied.encode(),
        )
    ):
        raise PermissionDeniedError("messenger gateway is unavailable")


@dataclass(frozen=True, repr=False)
class BotDelivery:
    channel: Channel
    token: str

    def send(self, context: RequestContext, payload: bytes) -> ProviderResult:  # noqa: PLR0911
        message = json.loads(payload)
        if not _CHAT.fullmatch(message["recipient"]):
            return ProviderResult("rejected", "private_chat_required")
        data = json.dumps(
            {
                "chat_id": message["recipient"],
                "text": f"{message['title']}\n{message['link']}",
                "disable_web_page_preview": True,
            }
        ).encode()
        endpoint = f"https://{_HOSTS[self.channel]}/bot{self.token}/sendMessage"
        request = Request(  # noqa: S310 - the URL uses only fixed HTTPS provider hosts
            endpoint, data=data, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with build_opener(NoRedirect()).open(request, timeout=15) as response:
                result = json.loads(response.read(_MAX_RESPONSE))
        except HTTPError as exc:
            if exc.code == HTTPStatus.TOO_MANY_REQUESTS:
                return ProviderResult("retryable", "provider_rate_limited")
            if exc.code in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
                return ProviderResult("renewal_required", "provider_authorization_required")
            if exc.code == HTTPStatus.BAD_REQUEST:
                return ProviderResult("rejected", "provider_rejected")
            return ProviderResult("inquiry_required", "transport_outcome_unknown")
        if result.get("ok") is not True:
            return ProviderResult("inquiry_required", "transport_outcome_unknown")
        message_id = result.get("result", {}).get("message_id")
        return ProviderResult(
            "accepted", reference=str(message_id) if isinstance(message_id, int) else None
        )

    def inquire(self, context: RequestContext) -> ProviderResult:
        return ProviderResult("inquiry_required", "provider_lookup_unavailable")


def configured(channel: Channel) -> BotDelivery | None:
    settings = get_settings()
    secret = settings.telegram_bot_token if channel == "telegram" else settings.bale_bot_token
    token = secret.get_secret_value() if secret else ""
    return BotDelivery(channel, token) if _TOKEN.fullmatch(token) else None
