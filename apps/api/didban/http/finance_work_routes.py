"""Finance work creation, assignment, and auditable outcomes."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.reporting import studio, work_queue

router = APIRouter(prefix="/api/companies/{company_id}/finance-work", tags=["finance work queue"])


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_membership_id: uuid.UUID
    due_on: date
    note: work_queue.Note


class Create(Assignment):
    request_key: studio.Name
    source: work_queue.Source
    reviewed_source_version: str | None = Field(default=None, min_length=1, max_length=120)


class Update(Assignment):
    version: int = Field(ge=1)
    status: work_queue.Status
    observed_irr: Annotated[str, Field(pattern=r"^-?[0-9]{1,38}$")] | None = None


@router.get("")
def list_cases(
    company_id: uuid.UUID,
    actor: CurrentActor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    mine: bool = False,
    status: work_queue.Status | None = None,
    kind: work_queue.Kind | None = None,
) -> list[work_queue.Case]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return work_queue.list_cases(
            session,
            access,
            limit=limit,
            offset=offset,
            pending_for_member=mine,
            status=status,
            kind=kind,
        )


@router.post("/preview")
def preview(
    company_id: uuid.UUID,
    actor: CurrentActor,
    body: work_queue.Source,
) -> work_queue.Evidence:
    with company_scope(actor, company_id) as (session, access):
        return work_queue.preview(session, access, body)


@router.get("/{case_id}")
def detail(company_id: uuid.UUID, actor: CurrentActor, case_id: uuid.UUID) -> work_queue.Case:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return work_queue.detail(session, access, case_id)


@router.post("", status_code=201)
def create(company_id: uuid.UUID, actor: CurrentActor, body: Create) -> work_queue.Case:
    with company_scope(actor, company_id) as (session, access):
        return work_queue.create(
            session,
            access,
            request_key=body.request_key,
            source=body.source,
            owner_membership_id=body.owner_membership_id,
            due_on=body.due_on,
            note=body.note,
            reviewed_source_version=body.reviewed_source_version,
        )


@router.put("/{case_id}")
def update(
    company_id: uuid.UUID,
    actor: CurrentActor,
    case_id: uuid.UUID,
    body: Update,
) -> work_queue.Case:
    with company_scope(actor, company_id) as (session, access):
        return work_queue.update(
            session,
            access,
            case_id,
            version=body.version,
            owner_membership_id=body.owner_membership_id,
            due_on=body.due_on,
            status=body.status,
            note=body.note,
            observed_irr=Decimal(body.observed_irr) if body.observed_irr is not None else None,
        )


@router.get("/{case_id}/history")
def history(
    company_id: uuid.UUID, actor: CurrentActor, case_id: uuid.UUID
) -> list[work_queue.Event]:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return work_queue.history(session, access, case_id)
