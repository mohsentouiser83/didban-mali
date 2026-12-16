"""Schedule and track delivery of a captured report."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.studio_routes import Digest
from didban.reporting import delivery, studio

router = APIRouter(
    prefix="/api/companies/{company_id}/report-deliveries",
    tags=["report deliveries"],
)


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_id: uuid.UUID
    report_version: int = Field(ge=1)
    digest: Digest
    recipient_membership_id: uuid.UUID
    channel: delivery.Channel
    request_key: studio.Name
    scheduled_for: AwareDatetime | None = None


class Retry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


@router.post("", status_code=201)
def schedule(company_id: uuid.UUID, actor: CurrentActor, body: Create) -> delivery.Delivery:
    with company_scope(actor, company_id) as (session, access):
        return delivery.schedule(
            session,
            access,
            report_id=body.report_id,
            report_version=body.report_version,
            approved_digest=body.digest,
            recipient_id=body.recipient_membership_id,
            channel=body.channel,
            request_key=body.request_key,
            scheduled_for=body.scheduled_for,
        )


@router.get("/{delivery_id}")
def get(company_id: uuid.UUID, actor: CurrentActor, delivery_id: uuid.UUID) -> delivery.Delivery:
    with company_scope(actor, company_id) as (session, access):
        return delivery.get(session, access, delivery_id)


@router.post("/{delivery_id}/retry")
def retry(
    company_id: uuid.UUID,
    actor: CurrentActor,
    delivery_id: uuid.UUID,
    body: Retry,
) -> delivery.Delivery:
    with company_scope(actor, company_id) as (session, access):
        return delivery.retry(session, access, delivery_id, body.version)


@router.post("/{delivery_id}/revoke")
def revoke(company_id: uuid.UUID, actor: CurrentActor, delivery_id: uuid.UUID) -> delivery.Delivery:
    with company_scope(actor, company_id) as (session, access):
        return delivery.get(session, access, delivery_id, revoke=True)
