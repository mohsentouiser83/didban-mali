"""Provider-facing contracts that retain external request identity through retries."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Final, Literal, Protocol

Family = Literal["bank", "store", "pos", "gateway", "fiscal", "email", "messaging", "ai"]
Operation = Literal["fetch", "send", "submit", "inquire", "infer"]
Outcome = Literal["accepted", "rejected", "retryable", "renewal_required", "inquiry_required"]

CAPABILITIES: Final[dict[Family, frozenset[Operation]]] = {
    "bank": frozenset({"fetch"}),
    "store": frozenset({"fetch"}),
    "pos": frozenset({"fetch"}),
    "gateway": frozenset({"fetch"}),
    "fiscal": frozenset({"submit", "inquire"}),
    "email": frozenset({"send", "inquire"}),
    "messaging": frozenset({"fetch", "send", "inquire"}),
    "ai": frozenset({"infer"}),
}


@dataclass(frozen=True)
class RequestContext:
    company_id: uuid.UUID
    connection_id: uuid.UUID
    request_id: uuid.UUID
    payload_digest: str


@dataclass(frozen=True)
class ProviderResult:
    outcome: Outcome
    reason: str | None = None
    reference: str | None = None


@dataclass(frozen=True)
class FetchResult:
    result: ProviderResult
    records: tuple[bytes, ...] = ()
    next_cursor: str | None = None


@dataclass(frozen=True)
class InferenceResult:
    result: ProviderResult
    content: bytes | None = None
    model_version: str | None = None


class ReadProvider(Protocol):
    """Company-scoped bank, store, POS, gateway, or messaging source."""

    def fetch(self, context: RequestContext, *, cursor: str | None = None) -> FetchResult: ...


class DeliveryProvider(Protocol):
    """Contract for an authorized email or messaging delivery."""

    def send(self, context: RequestContext, payload: bytes) -> ProviderResult: ...
    def inquire(self, context: RequestContext) -> ProviderResult: ...


class FiscalProvider(Protocol):
    """Contract for authorized statutory submission and its matching inquiry."""

    def submit(self, context: RequestContext, payload: bytes) -> ProviderResult: ...
    def inquire(self, context: RequestContext) -> ProviderResult: ...


class ModelProvider(Protocol):
    """Contract for validated, versioned AI inference inputs."""

    def infer(self, context: RequestContext, payload: bytes) -> InferenceResult: ...
