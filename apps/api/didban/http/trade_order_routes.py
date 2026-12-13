"""HTTP entry points for company purchase and sales order drafts."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Header, Query, status
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.trade import orders

router = APIRouter(prefix="/api/companies/{company_id}/trade/{kind}/orders", tags=["trade orders"])
DecimalInput = Annotated[str, Field(strict=True, pattern=orders.DECIMAL_PATTERN)]
RequestKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=orders.MAX_REQUEST_KEY)
]


def _require_iso_date(value: object) -> date:
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if value == parsed.isoformat():
            return parsed
    raise ValueError("use an ISO date in YYYY-MM-DD format")


ISODate = Annotated[date, BeforeValidator(_require_iso_date)]


class OrderLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    quantity: DecimalInput
    unit_price_irr: DecimalInput


class CreateOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_date: ISODate
    branch_id: uuid.UUID | None = None
    counterparty_id: uuid.UUID
    lines: list[OrderLineRequest] = Field(min_length=1, max_length=orders.MAX_LINES)

    def draft(self) -> orders.OrderDraftInput:
        return orders.OrderDraftInput(
            order_date=self.order_date,
            branch_id=self.branch_id,
            counterparty_id=self.counterparty_id,
            lines=tuple(orders.OrderLineInput(**line.model_dump()) for line in self.lines),
        )


class OrderSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: orders.OrderKind
    order_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    counterparty_name: str
    version: int
    status: orders.OrderStatus
    subtotal_irr: str
    created_at: datetime


class OrderLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    item_id: uuid.UUID
    item_name: str
    unit: str
    quantity: str
    unit_price_irr: str
    subtotal_irr: str


class OrderOut(OrderSummaryOut):
    lines: list[OrderLineOut]

    @classmethod
    def from_record(cls, record: orders.OrderRecord) -> OrderOut:
        summary = OrderSummaryOut.model_validate(record.summary)
        lines = [OrderLineOut.model_validate(line) for line in record.lines]
        return cls(**summary.model_dump(), lines=lines)


@router.get("", response_model=list[OrderSummaryOut])
def list_orders(
    company_id: uuid.UUID,
    kind: orders.OrderKind,
    actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[OrderSummaryOut]:
    with company_scope(actor, company_id) as (session, access):
        summaries = orders.list_orders(session, access, kind=kind, limit=limit, offset=offset)
        return [OrderSummaryOut.model_validate(summary) for summary in summaries]


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    company_id: uuid.UUID,
    kind: orders.OrderKind,
    body: CreateOrderRequest,
    idempotency_key: RequestKey,
    actor: CurrentActor,
) -> OrderOut:
    with company_scope(actor, company_id) as (session, access):
        record = orders.create_draft(
            session, access, kind=kind, request_key=idempotency_key, draft=body.draft()
        )
        return OrderOut.from_record(record)


@router.get("/{order_id}", response_model=OrderOut)
def read_order(
    company_id: uuid.UUID, kind: orders.OrderKind, order_id: uuid.UUID, actor: CurrentActor
) -> OrderOut:
    with company_scope(actor, company_id) as (session, access):
        return OrderOut.from_record(
            orders.order_detail(session, access, kind=kind, order_id=order_id)
        )


ROUTERS: tuple[APIRouter, ...] = (router,)
