"""Backend routes for finance automation schedules and their execution history."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.reporting import automation

router = APIRouter(
    prefix="/api/companies/{company_id}/finance-automation",
    tags=["finance automation"],
)


class Cancel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


@router.post("", status_code=201)
def create(
    company_id: uuid.UUID,
    actor: CurrentActor,
    body: automation.Definition,
) -> automation.Rule:
    with company_scope(actor, company_id) as (session, access):
        return automation.create(session, access, body)


@router.get("/{rule_id}")
def get(company_id: uuid.UUID, actor: CurrentActor, rule_id: uuid.UUID) -> automation.Rule:
    with company_scope(actor, company_id) as (session, access):
        return automation.get(session, access, rule_id)


@router.post("/{rule_id}/cancel")
def cancel(
    company_id: uuid.UUID,
    actor: CurrentActor,
    rule_id: uuid.UUID,
    body: Cancel,
) -> automation.Rule:
    with company_scope(actor, company_id) as (session, access):
        return automation.cancel(session, access, rule_id, body.version)


@router.get("/{rule_id}/history")
def history(
    company_id: uuid.UUID,
    actor: CurrentActor,
    rule_id: uuid.UUID,
) -> list[automation.Run]:
    with company_scope(actor, company_id) as (session, access):
        return automation.history(session, access, rule_id)
