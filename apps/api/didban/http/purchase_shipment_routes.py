"""Shipment registration, customs evidence, and receipt links for purchase orders."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field

from didban.company import service as numbering
from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import ISODate, RequestKey
from didban.trade import purchase_shipments as shipments

router = APIRouter(
    prefix="/api/companies/{company_id}/trade/purchase/orders/{order_id}/shipments",
    tags=["purchase shipments"],
)


class RegisterShipmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: str = Field(min_length=1, max_length=120)
    carrier: str = Field(min_length=1, max_length=200)
    transport_reference: str = Field(min_length=1, max_length=120)
    opened_on: ISODate
    evidence: str = Field(min_length=1, max_length=500)


class ShipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str | None = None
    order_id: uuid.UUID
    reference: str
    carrier: str
    transport_reference: str
    opened_on: date
    evidence: str
    version: int
    created_by: uuid.UUID
    created_at: datetime


class ShipmentEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    kind: shipments.EventKind
    occurred_on: ISODate
    reference: str = Field(min_length=1, max_length=120)
    evidence: str = Field(min_length=1, max_length=500)
    receipt_id: uuid.UUID | None = None


class ShipmentEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    kind: shipments.EventKind
    occurred_on: date
    reference: str
    evidence: str
    receipt_id: uuid.UUID | None
    created_by: uuid.UUID
    created_at: datetime


class ShipmentDetailOut(ShipmentOut):
    events: list[ShipmentEventOut]


@router.get("")
def list_purchase_shipments(
    company_id: uuid.UUID, order_id: uuid.UUID, actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ShipmentOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = shipments.list_shipments(session, access, order_id, limit=limit, offset=offset)
        return [ShipmentOut.model_validate(row).model_copy(update={"number":
            numbering.document_number(session, company_id, "purchase_shipment", row.id)})
            for row in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def register_purchase_shipment(
    company_id: uuid.UUID, order_id: uuid.UUID, body: RegisterShipmentRequest,
    actor: CurrentActor, request_key: RequestKey,
) -> ShipmentOut:
    with company_scope(actor, company_id) as (session, access):
        shipment = shipments.create(
            session, access, order_id, request_key=request_key,
            values=shipments.ShipmentInput(**body.model_dump()),
        )
        return ShipmentOut.model_validate(shipment).model_copy(update={"number":
            numbering.document_number(session, company_id, "purchase_shipment", shipment.id)})


@router.get("/{shipment_id}")
def get_purchase_shipment(
    company_id: uuid.UUID, order_id: uuid.UUID, shipment_id: uuid.UUID, actor: CurrentActor,
) -> ShipmentDetailOut:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        shipment, events = shipments.detail(session, access, order_id, shipment_id)
        details = ShipmentOut.model_validate(shipment).model_dump()
        details["number"] = numbering.document_number(
            session, company_id, "purchase_shipment", shipment.id
        )
        return ShipmentDetailOut(
            **details,
            events=[ShipmentEventOut.model_validate(event) for event in events],
        )


@router.post("/{shipment_id}/events", status_code=status.HTTP_201_CREATED)
def add_purchase_shipment_event(
    company_id: uuid.UUID, order_id: uuid.UUID, shipment_id: uuid.UUID,
    body: ShipmentEventRequest, actor: CurrentActor,
) -> ShipmentEventOut:
    with company_scope(actor, company_id) as (session, access):
        event = shipments.append_event(
            session, access, order_id, shipment_id, shipments.EventInput(**body.model_dump()),
        )
        return ShipmentEventOut.model_validate(event)
