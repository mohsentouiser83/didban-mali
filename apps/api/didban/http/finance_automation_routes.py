"""Backend routes for finance automation schedules and their execution history."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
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


@router.get("")
def list_rules(
    company_id: uuid.UUID,
    actor: CurrentActor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[automation.RuleSummary]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return automation.list_rules(session, access, offset=offset, limit=limit)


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
