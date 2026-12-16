"""Checkbooks, local check registration, cancellation and dated queries."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.treasury_routes import Evidence, ISODate, Reference, RequestKey, WholeRial
from didban.treasury import checks

router = APIRouter(prefix="/api/companies/{company_id}/treasury", tags=["checks"])
Leaf = Annotated[int, Field(strict=True, ge=1, le=9_223_372_036_854_775_807)]


class CheckbookInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bank_account_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    reference: Reference
    first_leaf: Leaf
    last_leaf: Leaf


class CheckbookOut(CheckbookInput):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime


class RegisterCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: checks.Direction
    branch_id: uuid.UUID | None = None
    counterparty_id: uuid.UUID
    reference: Reference
    evidence: Evidence
    instrument_date: ISODate
    due_date: ISODate
    amount_irr: WholeRial
    checkbook_id: uuid.UUID | None = None
    leaf_number: Leaf | None = None
    replaces_check_id: uuid.UUID | None = None


class CancelCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Evidence


@router.get("/checkbooks", response_model=list[CheckbookOut])
def list_checkbooks(company_id: uuid.UUID, actor: CurrentActor) -> list[CheckbookOut]:
    with company_scope(actor, company_id) as (session, access):
        return [CheckbookOut.model_validate(row) for row in checks.list_checkbooks(session, access)]


@router.post("/checkbooks", response_model=CheckbookOut, status_code=201)
def create_checkbook(
    company_id: uuid.UUID, body: CheckbookInput, actor: CurrentActor
) -> CheckbookOut:
    with company_scope(actor, company_id) as (session, access):
        return CheckbookOut.model_validate(
            checks.create_checkbook(session, access, **body.model_dump())
        )


@router.get("/checks", response_model=list[checks.CheckRecord])
def list_checks(
    company_id: uuid.UUID,
    actor: CurrentActor,
    due_from: Annotated[ISODate | None, Query()] = None,
    due_through: Annotated[ISODate | None, Query()] = None,
    direction: checks.Direction | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=250)] = 100,
) -> list[checks.CheckRecord]:
    with company_scope(actor, company_id) as (session, access):
        return checks.list_checks(
            session,
            access,
            due_from=due_from,
            due_through=due_through,
            direction=direction,
            offset=offset,
            limit=limit,
        )


@router.post("/checks", response_model=checks.CheckRecord, status_code=201)
def register_check(
    company_id: uuid.UUID,
    body: RegisterCheck,
    request_key: RequestKey,
    actor: CurrentActor,
) -> checks.CheckRecord:
    with company_scope(actor, company_id) as (session, access):
        return checks.create(
            session, access, values=checks.CheckInput(**body.model_dump()), request_key=request_key
        )


@router.get("/checks/{check_id}", response_model=checks.CheckRecord)
def get_check(
    company_id: uuid.UUID, check_id: uuid.UUID, actor: CurrentActor
) -> checks.CheckRecord:
    with company_scope(actor, company_id) as (session, access):
        return checks.get(session, access, check_id)


@router.post("/checks/{check_id}/cancel", response_model=checks.CheckRecord)
def cancel_check(
    company_id: uuid.UUID,
    check_id: uuid.UUID,
    body: CancelCheck,
    actor: CurrentActor,
) -> checks.CheckRecord:
    with company_scope(actor, company_id) as (session, access):
        return checks.cancel(session, access, check_id, reason=body.reason)
