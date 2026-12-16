"""Optional, installation-configured HTTPS transport for the model contract."""

from __future__ import annotations

import json
import re
import ssl
from dataclasses import dataclass
from http import HTTPStatus
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, Request, build_opener

from didban.integrations.contracts import InferenceResult, ProviderResult, RequestContext
from didban.integrations.http_transport import NoRedirect
from didban.settings import Settings

_MAX_RESPONSE_BYTES = 256 * 1024
_MAX_MODEL_VERSION = 160
_FIRST_VISIBLE_CODEPOINT = 32
_BEARER = re.compile(r"[A-Za-z0-9._~+/=-]+")


def _valid_endpoint(value: str) -> bool:
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        return False
    return (
        url.scheme == "https"
        and bool(url.hostname)
        and url.username is None
        and url.password is None
        and (port is None or port > 0)
        and not url.query
        and not url.fragment
        and not any(
            character.isspace() or ord(character) < _FIRST_VISIBLE_CODEPOINT for character in value
        )
    )


def _http_error(status: int) -> ProviderResult:
    if status in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
        return ProviderResult("renewal_required", "model_gateway_authorization_required")
    if status in {HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.SERVICE_UNAVAILABLE}:
        return ProviderResult("retryable", "model_gateway_busy")
    if status in {
        HTTPStatus.BAD_REQUEST,
        HTTPStatus.NOT_FOUND,
        HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        HTTPStatus.UNPROCESSABLE_ENTITY,
    }:
        return ProviderResult("rejected", "model_gateway_rejected")
    return ProviderResult("inquiry_required", "model_outcome_unknown")


@dataclass(frozen=True, repr=False)
class HttpsModelGateway:
    endpoint: str
    token: str

    def infer(self, context: RequestContext, payload: bytes) -> InferenceResult:
        if not _valid_endpoint(self.endpoint) or not _BEARER.fullmatch(self.token):
            return InferenceResult(ProviderResult("renewal_required", "model_gateway_unconfigured"))
        request = Request(  # noqa: S310 - validated HTTPS installation setting; redirects disabled
            self.endpoint,
            data=payload,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Idempotency-Key": str(context.request_id),
                "X-Didban-Company": str(context.company_id),
                "X-Didban-Payload-Digest": context.payload_digest,
            },
            method="POST",
        )
        opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
        try:
            with opener.open(request, timeout=30) as response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            with exc:
                return InferenceResult(_http_error(exc.code))
        except OSError:
            return InferenceResult(ProviderResult("inquiry_required", "model_outcome_unknown"))
        return _decode(raw)


def _decode(raw: bytes) -> InferenceResult:
    invalid = InferenceResult(ProviderResult("rejected", "invalid_model_gateway_response"))
    if len(raw) > _MAX_RESPONSE_BYTES:
        return invalid
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, ValueError):
        return invalid
    if not isinstance(data, dict):
        return invalid
    version = data.get("model_version")
    content = data.get("content")
    if (
        not isinstance(version, str)
        or not 1 <= len(version.strip()) <= _MAX_MODEL_VERSION
        or not isinstance(content, dict)
    ):
        return invalid
    return InferenceResult(
        ProviderResult("accepted"),
        json.dumps(content, ensure_ascii=False).encode(),
        version.strip(),
    )


def configured(settings: Settings) -> HttpsModelGateway | None:
    endpoint = settings.model_gateway_url or ""
    secret = settings.model_gateway_token
    token = secret.get_secret_value() if secret else ""
    if not _valid_endpoint(endpoint) or not _BEARER.fullmatch(token):
        return None
    return HttpsModelGateway(endpoint, token)
