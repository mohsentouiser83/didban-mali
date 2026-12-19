"""HTTP contracts for inventory reservations and sellable quantities."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.inventory import reservations

router = APIRouter(tags=["inventory reservations"])


class ReservationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: uuid.UUID
    order_line_id: uuid.UUID
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=0)


class ReservationVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)


class ReservationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    order_line_id: uuid.UUID
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    lot_id: uuid.UUID | None
    quantity: Decimal
    consumed_quantity: Decimal
    status: str
    version: int
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SellableOut(BaseModel):
    quantity: Decimal


@router.post(
    "/api/companies/{company_id}/inventory/reservations",
    response_model=ReservationOut,
    status_code=201,
)
def create_reservation(
    company_id: uuid.UUID, body: ReservationCreateRequest, actor: CurrentActor
) -> ReservationOut:
    with company_scope(actor, company_id) as (session, access):
        value = reservations.ReservationInput(**body.model_dump())
        return ReservationOut.model_validate(reservations.create(session, access, value=value))


@router.get("/api/companies/{company_id}/inventory/reservations")
def list_reservations(
    company_id: uuid.UUID, order_id: uuid.UUID, actor: CurrentActor,
) -> list[ReservationOut]:
    with company_scope(actor, company_id) as (session, access):
        return [ReservationOut.model_validate(row) for row in reservations.list_for_order(
            session, access, order_id,
        )]


@router.get(
    "/api/companies/{company_id}/inventory/reservations/{reservation_id}",
    response_model=ReservationOut,
)
def get_reservation(
    company_id: uuid.UUID, reservation_id: uuid.UUID, actor: CurrentActor
) -> ReservationOut:
    with company_scope(actor, company_id) as (session, access):
        return ReservationOut.model_validate(reservations.get(session, access, reservation_id))


@router.post(
    "/api/companies/{company_id}/inventory/reservations/{reservation_id}/release",
    response_model=ReservationOut,
)
def release_reservation(
    company_id: uuid.UUID,
    reservation_id: uuid.UUID,
    body: ReservationVersionRequest,
    actor: CurrentActor,
) -> ReservationOut:
    with company_scope(actor, company_id) as (session, access):
        return ReservationOut.model_validate(
            reservations.release(
                session, access, reservation_id=reservation_id, version=body.version
            )
        )


@router.post(
    "/api/companies/{company_id}/inventory/sellable",
    response_model=SellableOut,
)
def sellable(
    company_id: uuid.UUID, body: ReservationCreateRequest, actor: CurrentActor
) -> SellableOut:
    with company_scope(actor, company_id) as (session, access):
        value = reservations.ReservationInput(**body.model_dump())
        return SellableOut(quantity=reservations.sellable_quantity(session, access, value=value))


ROUTERS: tuple[APIRouter, ...] = (router,)
