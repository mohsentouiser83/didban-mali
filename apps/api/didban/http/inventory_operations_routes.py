"""HTTP contracts for warehouse transfers and quarantine/release operations."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.inventory import operations, profiles

router = APIRouter(prefix="/api/companies/{company_id}/inventory", tags=["inventory operations"])


class LotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    lot_code: str = Field(min_length=1, max_length=60)
    expires_on: date | None = None


class LotOut(LotRequest):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


@router.post("/lots", status_code=status.HTTP_201_CREATED)
def register_lot(company_id: uuid.UUID, body: LotRequest, actor: CurrentActor) -> LotOut:
    with company_scope(actor, company_id) as (session, access):
        return LotOut.model_validate(profiles.register_lot(session, access, **body.model_dump()))


class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID
    line_id: uuid.UUID
    document_date: date
    journal_id: uuid.UUID
    item_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=0)


class TransferReceiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID
    line_id: uuid.UUID
    document_date: date
    journal_id: uuid.UUID
    item_id: uuid.UUID
    transit_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=0)


class StateChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID
    line_id: uuid.UUID
    document_date: date
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=0)


class MovementOut(BaseModel):
    id: uuid.UUID
    posting_sequence: int
    quantity: Decimal
    value_irr: Decimal


class MovementPairOut(BaseModel):
    outbound: MovementOut
    inbound: MovementOut


def _outcome(value: operations.MovementPair) -> MovementPairOut:
    return MovementPairOut(
        outbound=MovementOut(
            id=value.outbound.movement_id,
            posting_sequence=value.outbound.posting_sequence,
            quantity=value.outbound.quantity,
            value_irr=value.outbound.value_irr,
        ),
        inbound=MovementOut(
            id=value.inbound.movement_id,
            posting_sequence=value.inbound.posting_sequence,
            quantity=value.inbound.quantity,
            value_irr=value.inbound.value_irr,
        ),
    )


@router.post("/transfers", response_model=MovementPairOut, status_code=status.HTTP_201_CREATED)
def create_transfer(
    company_id: uuid.UUID, body: TransferRequest, actor: CurrentActor
) -> MovementPairOut:
    with company_scope(actor, company_id) as (session, access):
        return _outcome(operations.create_transfer(session, access, **body.model_dump()))


@router.post("/transfers/receive", response_model=MovementPairOut)
def receive_transfer(
    company_id: uuid.UUID, body: TransferReceiveRequest, actor: CurrentActor
) -> MovementPairOut:
    with company_scope(actor, company_id) as (session, access):
        return _outcome(operations.receive_transfer(session, access, **body.model_dump()))


@router.post("/quarantine", response_model=MovementPairOut, status_code=status.HTTP_201_CREATED)
def quarantine(
    company_id: uuid.UUID, body: StateChangeRequest, actor: CurrentActor
) -> MovementPairOut:
    with company_scope(actor, company_id) as (session, access):
        return _outcome(
            operations.change_stock_state(
                session, access, from_state="available", to_state="quarantined", **body.model_dump()
            )
        )


@router.post("/release", response_model=MovementPairOut)
def release(
    company_id: uuid.UUID, body: StateChangeRequest, actor: CurrentActor
) -> MovementPairOut:
    with company_scope(actor, company_id) as (session, access):
        return _outcome(
            operations.change_stock_state(
                session, access, from_state="quarantined", to_state="available", **body.model_dump()
            )
        )


ROUTERS: tuple[APIRouter, ...] = (router,)
