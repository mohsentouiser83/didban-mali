"""Explicitly configured SMTP delivery of authenticated report links."""

from __future__ import annotations

import json
import smtplib
import ssl
from contextlib import suppress
from dataclasses import dataclass
from email.headerregistry import Address
from email.message import EmailMessage
from typing import Literal

from didban.integrations.contracts import ProviderResult, RequestContext
from didban.settings import Settings

TLSMode = Literal["implicit_tls", "starttls"]
_SMTP_TEMPORARY_MIN = 400
_SMTP_PERMANENT_MIN = 500


def _address(value: str) -> Address:
    address = Address(addr_spec=value)
    if not address.domain or not address.username:
        raise ValueError("email address requires complete mailbox")
    return address


def _response(code: int) -> ProviderResult:
    if _SMTP_TEMPORARY_MIN <= code < _SMTP_PERMANENT_MIN:
        return ProviderResult("retryable", "smtp_temporarily_rejected")
    return ProviderResult("rejected", "smtp_rejected")


def _interrupted(exc: OSError, *, submitted: bool) -> ProviderResult:
    if submitted:
        return ProviderResult("inquiry_required", "smtp_outcome_unknown")
    if isinstance(exc, ssl.SSLError):
        return ProviderResult("renewal_required", "smtp_authorization_or_tls_required")
    return ProviderResult("retryable", "smtp_unavailable")


@dataclass(frozen=True, repr=False)
class SmtpDelivery:
    host: str
    port: int
    mode: TLSMode
    sender: str
    username: str
    password: str

    def _message(self, context: RequestContext, payload: bytes) -> EmailMessage:
        fields = json.loads(payload)
        sender = _address(self.sender)
        message = EmailMessage()
        message["From"] = sender
        message["To"] = _address(fields["recipient"])
        message["Subject"] = " ".join(fields["title"].splitlines())
        message["Message-ID"] = f"<{context.request_id}@{sender.domain}>"
        message.set_content(
            f"برای مشاهدهٔ نسخهٔ ثبت‌شدهٔ گزارش، وارد دیدبان مالی شوید.\n\n{fields['link']}"
        )
        return message

    def send(  # noqa: PLR0911 - failure outcomes distinguish explicit rejection and ambiguous submission
        self, context: RequestContext, payload: bytes
    ) -> ProviderResult:
        try:
            message = self._message(context, payload)
        except (ValueError, KeyError, TypeError):
            return ProviderResult("rejected", "invalid_email_payload")
        client = None
        submitted = False
        tls = ssl.create_default_context()
        try:
            if self.mode == "implicit_tls":
                client = smtplib.SMTP_SSL(self.host, self.port, timeout=20, context=tls)
            else:
                client = smtplib.SMTP(self.host, self.port, timeout=20)
                client.starttls(context=tls)
            if self.username:
                client.login(self.username, self.password)
            submitted = True
            refused = client.send_message(message)
            if refused:
                return _response(next(iter(refused.values()))[0])
            return ProviderResult("accepted", reference=str(context.request_id))
        except (smtplib.SMTPAuthenticationError, smtplib.SMTPNotSupportedError):
            return ProviderResult("renewal_required", "smtp_authorization_or_tls_required")
        except smtplib.SMTPRecipientsRefused as exc:
            return _response(next(iter(exc.recipients.values()))[0])
        except smtplib.SMTPResponseException as exc:
            return _response(exc.smtp_code)
        except OSError as exc:
            return _interrupted(exc, submitted=submitted)
        finally:
            if client is not None:
                with suppress(OSError):
                    client.close()

    def inquire(self, context: RequestContext) -> ProviderResult:
        return ProviderResult("inquiry_required", "smtp_lookup_unavailable")


def configured(settings: Settings) -> SmtpDelivery | None:
    host = (settings.email_smtp_host or "").strip()
    sender = (settings.email_smtp_from or "").strip()
    username = settings.email_smtp_username or ""
    secret = settings.email_smtp_password
    password = secret.get_secret_value() if secret else ""
    if not host or not sender or bool(username) != bool(password):
        return None
    if any(character.isspace() or character in "/@" for character in host):
        return None
    try:
        _address(sender)
    except ValueError:
        return None
    mode = settings.email_smtp_tls
    port = settings.email_smtp_port or (465 if mode == "implicit_tls" else 587)
    return SmtpDelivery(host, port, mode, sender, username, password)
