"""Database lifecycle for provider work, independent of live connector implementations."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, cast

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, authorize_user
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.integrations import model_usage
from didban.integrations.contracts import (
    CAPABILITIES,
    Family,
    Operation,
    Outcome,
    ProviderResult,
    RequestContext,
)
from didban.integrations.models import ProviderRequest, ProviderRequestEvent

State = Literal["queued", "in_flight"] | Outcome
_DIGEST = re.compile(r"[0-9a-f]{64}")
_KEY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9:_-]{0,119}")
_REASON = re.compile(r"[a-z][a-z0-9_]{0,59}")
_REFERENCE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9:_.+/=-]{0,159}")


@dataclass(frozen=True)
class Work:
    context: RequestContext
    family: Family
    operation: Operation
    state: State
    version: int


def _view(request: ProviderRequest, event: ProviderRequestEvent) -> Work:
    return Work(
        RequestContext(
            request.company_id, request.connection_id, request.id, request.payload_digest
        ),
        cast(Family, request.family),
        cast(Operation, request.operation),
        cast(State, event.state),
        event.version,
    )


def _current(session: Session, request: ProviderRequest) -> ProviderRequestEvent:
    event = session.get(
        ProviderRequestEvent, (request.company_id, request.id, request.current_version)
    )
    if event is None:
        raise RuntimeError("provider request event is missing")
    return event


def _transition(
    session: Session,
    request: ProviderRequest,
    *,
    state: State,
    reason: str | None = None,
    reference: str | None = None,
    inference_attempt_at: datetime | None = None,
) -> Work:
    event = ProviderRequestEvent(
        company_id=request.company_id,
        request_id=request.id,
        version=request.current_version + 1,
        state=state,
        reason=reason,
        reference=reference,
        inference_attempt_at=inference_attempt_at,
    )
    request.current_version = event.version
    session.add(event)
    session.flush()
    return _view(request, event)


def reserve(
    session: Session,
    access: CompanyAccess,
    *,
    family: Family,
    operation: Operation,
    connection_id: uuid.UUID,
    intent_key: str,
    payload_digest: str,
    module: str,
    action: str,
) -> Work:
    """Record the exact authorized domain intent before handing work to a connector."""
    authorize_user(
        session,
        user_id=access.actor.user_id,
        company_id=access.company_id,
        module=module,
        action=action,
    )
    if (
        operation == "inquire"
        or operation not in CAPABILITIES.get(family, ())
        or not _KEY.fullmatch(intent_key)
    ):
        raise InvalidInputError("invalid provider request identity")
    if not _DIGEST.fullmatch(payload_digest):
        raise InvalidInputError("invalid provider payload digest")
    identity = {
        "company_id": access.company_id,
        "connection_id": connection_id,
        "family": family,
        "operation": operation,
        "intent_key": intent_key,
    }
    created = session.scalar(
        insert(ProviderRequest)
        .values(
            id=uuid.uuid4(),
            **identity,
            current_version=1,
            payload_digest=payload_digest,
            requested_by=access.actor.user_id,
            permission_module=module,
            permission_action=action,
        )
        .on_conflict_do_nothing(index_elements=list(identity))
        .returning(ProviderRequest.id)
    )
    request = session.scalar(select(ProviderRequest).filter_by(**identity))
    if request is None:
        raise RuntimeError("provider request was not persisted")
    if (
        request.payload_digest,
        request.requested_by,
        request.permission_module,
        request.permission_action,
    ) != (payload_digest, access.actor.user_id, module, action):
        raise ConflictError("provider request identity is already in use")
    if created is not None:
        session.add(
            ProviderRequestEvent(
                company_id=request.company_id,
                request_id=request.id,
                version=1,
                state="queued",
            )
        )
        session.flush()
    return _view(request, _current(session, request))


def _locked(
    session: Session, context: RequestContext, expected_version: int
) -> tuple[ProviderRequest, ProviderRequestEvent]:
    request = session.scalar(
        select(ProviderRequest)
        .where(
            ProviderRequest.company_id == context.company_id,
            ProviderRequest.id == context.request_id,
            ProviderRequest.connection_id == context.connection_id,
            ProviderRequest.payload_digest == context.payload_digest,
        )
        .with_for_update()
    )
    if request is None:
        raise NotFoundError("provider request not found")
    current = _current(session, request)
    if current.version != expected_version:
        raise ConflictError("provider request changed", field_name="version")
    return request, current


def begin_attempt(
    session: Session,
    context: RequestContext,
    *,
    expected_version: int,
    renewed: bool = False,
    meter_model_call: bool = False,
) -> Work:
    """Recheck the original authority and commit the attempt marker before provider I/O."""
    request, current = _locked(session, context, expected_version)
    authorize_user(
        session,
        user_id=request.requested_by,
        company_id=request.company_id,
        module=request.permission_module,
        action=request.permission_action,
    )
    renewal = current.state == "renewal_required" and renewed
    if not renewal and current.state not in {"queued", "retryable"}:
        raise ConflictError("provider request cannot start from its current state")
    metered_at = None
    if meter_model_call:
        if (request.family, request.operation) != ("ai", "infer"):
            raise InvalidInputError("only model inference can be metered")
        metered_at = model_usage.attempt_time(session, request.company_id)
        if metered_at is None:
            return _transition(session, request, state="rejected", reason=model_usage.LIMIT_REASON)
    return _transition(
        session,
        request,
        state="in_flight",
        reason="connection_renewed" if renewal else None,
        inference_attempt_at=metered_at,
    )


def authorize_inquiry(session: Session, context: RequestContext, *, expected_version: int) -> Work:
    request, current = _locked(session, context, expected_version)
    authorize_user(
        session,
        user_id=request.requested_by,
        company_id=request.company_id,
        module=request.permission_module,
        action=request.permission_action,
    )
    if current.state != "inquiry_required" or "inquire" not in CAPABILITIES[request.family]:
        raise ConflictError("provider request does not support inquiry")
    return _view(request, current)


def finish_attempt(
    session: Session,
    context: RequestContext,
    *,
    expected_version: int,
    result: ProviderResult,
    inquiry: bool = False,
) -> Work:
    """Record factual provider results, including unknown outcomes that require inquiry."""
    request, current = _locked(session, context, expected_version)
    if inquiry:
        if current.state != "inquiry_required":
            raise ConflictError("provider request does not require inquiry")
        if result.outcome not in {"accepted", "rejected", "inquiry_required"}:
            raise InvalidInputError("inquiry cannot clear an unknown outcome")
    elif current.state != "in_flight":
        raise ConflictError("provider request is not in flight")
    if result.reason is not None and not _REASON.fullmatch(result.reason):
        raise InvalidInputError("provider reason must be a code")
    if result.reference is not None and not _REFERENCE.fullmatch(result.reference):
        raise InvalidInputError("provider reference is invalid")
    if inquiry and current.reference and result.reference and current.reference != result.reference:
        raise InvalidInputError("inquiry reference does not match the original provider request")
    state = result.outcome
    if request.family == "fiscal" and request.operation == "submit" and not inquiry:
        if state == "accepted":
            state = "inquiry_required"
    return _transition(
        session,
        request,
        state=state,
        reason=result.reason,
        reference=result.reference or current.reference,
    )
