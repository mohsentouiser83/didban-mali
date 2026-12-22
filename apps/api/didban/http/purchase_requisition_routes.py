"""Purchase requisition review and conversion to the shared purchase draft workflow."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import DecimalInput, ISODate, RequestKey
from didban.trade import requisitions

router = APIRouter(
    prefix="/api/companies/{company_id}/stage2/replenishment/requests",
    tags=["purchase requisitions"],
)
Version = Annotated[int, Field(strict=True, ge=1)]


class SubmitRequisitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: uuid.UUID
    order_date: ISODate
    basis: requisitions.Basis
    review_digest: Digest


class ConvertRequisitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["convert"]
    version: Version
    counterparty_id: uuid.UUID
    unit_price_irr: DecimalInput


class DismissRequisitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["dismiss"]
    version: Version
    reason: str = Field(min_length=1, max_length=500)


class ConvertQuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["convert_quote"]
    version: Version
    quote_id: uuid.UUID
    comparison_digest: Digest
    reason: str = Field(min_length=1, max_length=500)


ReviewRequest = Annotated[
    ConvertRequisitionRequest | ConvertQuoteRequest | DismissRequisitionRequest,
    Field(discriminator="action"),
]


class RequisitionDetails(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    policy_id: uuid.UUID
    policy_version: int
    order_date: date
    basis: requisitions.Basis
    quantity: Decimal
    preview_digest: str
    evidence: dict[str, str | int | bool | None]
    status: requisitions.Status
    version: int
    created_by: uuid.UUID
    created_at: datetime
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    dismissal_reason: str | None
    purchase_order_id: uuid.UUID | None
    selected_quote_id: uuid.UUID | None
    quote_comparison_digest: str | None
    quote_selection_reason: str | None


class SubmitSupplierQuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID
    reference: str = Field(min_length=1, max_length=120)
    quoted_on: ISODate
    valid_until: ISODate
    expected_delivery_date: ISODate | None = None
    quantity: DecimalInput
    unit_price_irr: DecimalInput
    evidence: str = Field(min_length=1, max_length=500)


class SupplierQuoteDetails(SubmitSupplierQuoteRequest):
    model_config = ConfigDict(from_attributes=True)

    unit_price_irr: Decimal
    quantity: Decimal
    quoted_on: date
    valid_until: date
    expected_delivery_date: date | None
    id: uuid.UUID
    supplier_name: str
    created_by: uuid.UUID
    created_at: datetime


class SupplierQuoteOut(SupplierQuoteDetails):
    number: str | None = None
    total_irr: Decimal
    date_status: requisitions.QuoteDateStatus

    @classmethod
    def from_record(cls, record: requisitions.QuoteRecord) -> SupplierQuoteOut:
        detail = SupplierQuoteDetails.model_validate(record.quote)
        return cls(
            **detail.model_dump(), total_irr=record.total_irr, date_status=record.date_status,
            number=record.number
        )


class SupplierQuoteComparisonOut(BaseModel):
    requisition_id: uuid.UUID
    version: int
    planned_order_date: date
    quantity: Decimal
    comparison_digest: str
    quotes: list[SupplierQuoteOut]


class RequisitionOut(RequisitionDetails):
    number: str | None = None
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None

    @classmethod
    def from_record(cls, record: requisitions.RequisitionRecord) -> RequisitionOut:
        details = RequisitionDetails.model_validate(record.requisition)
        return cls(
            **details.model_dump(),
            number=record.number,
            item_id=record.item_id,
            warehouse_id=record.warehouse_id,
            branch_id=record.branch_id,
        )


@router.get("")
def list_requisitions(
    company_id: uuid.UUID,
    actor: CurrentActor,
    status: requisitions.Status | None = None,
    warehouse_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[RequisitionOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = requisitions.list_requests(
            session,
            access,
            status=status,
            warehouse_id=warehouse_id,
            limit=limit,
            offset=offset,
        )
        return [RequisitionOut.from_record(row) for row in rows]


@router.post("", status_code=201)
def submit_requisition(
    company_id: uuid.UUID,
    body: SubmitRequisitionRequest,
    idempotency_key: RequestKey,
    actor: CurrentActor,
) -> RequisitionOut:
    with company_scope(actor, company_id) as (session, access):
        record = requisitions.submit(
            session,
            access,
            value=requisitions.RequisitionInput(**body.model_dump()),
            request_key=idempotency_key,
        )
        return RequisitionOut.from_record(record)


@router.get("/{request_id}")
def read_requisition(
    company_id: uuid.UUID,
    request_id: uuid.UUID,
    actor: CurrentActor,
) -> RequisitionOut:
    with company_scope(actor, company_id) as (session, access):
        return RequisitionOut.from_record(requisitions.get(session, access, request_id))


@router.post("/{request_id}/review")
def review_requisition(
    company_id: uuid.UUID,
    request_id: uuid.UUID,
    body: ReviewRequest,
    actor: CurrentActor,
) -> RequisitionOut:
    decision: (
        requisitions.ConvertInput | requisitions.ConvertQuoteInput | requisitions.DismissInput
    )
    if isinstance(body, ConvertRequisitionRequest):
        decision = requisitions.ConvertInput(
            body.version, body.counterparty_id, body.unit_price_irr
        )
    elif isinstance(body, ConvertQuoteRequest):
        decision = requisitions.ConvertQuoteInput(
            body.version,
            body.quote_id,
            body.comparison_digest,
            body.reason,
        )
    else:
        decision = requisitions.DismissInput(body.version, body.reason)
    with company_scope(actor, company_id) as (session, access):
        return RequisitionOut.from_record(
            requisitions.review(
                session,
                access,
                request_id=request_id,
                decision=decision,
            )
        )


@router.get("/{request_id}/supplier-quotes")
def compare_supplier_quotes(
    company_id: uuid.UUID,
    request_id: uuid.UUID,
    actor: CurrentActor,
) -> SupplierQuoteComparisonOut:
    with company_scope(actor, company_id) as (session, access):
        comparison = requisitions.compare_quotes(session, access, request_id)
        request = comparison.requisition
        return SupplierQuoteComparisonOut(
            requisition_id=request.id,
            version=request.version,
            planned_order_date=request.order_date,
            quantity=request.quantity,
            comparison_digest=comparison.comparison_digest,
            quotes=[SupplierQuoteOut.from_record(record) for record in comparison.quotes],
        )


@router.post("/{request_id}/supplier-quotes", status_code=201)
def submit_supplier_quote(
    company_id: uuid.UUID,
    request_id: uuid.UUID,
    body: SubmitSupplierQuoteRequest,
    idempotency_key: RequestKey,
    actor: CurrentActor,
) -> SupplierQuoteOut:
    with company_scope(actor, company_id) as (session, access):
        return SupplierQuoteOut.from_record(
            requisitions.submit_quote(
                session,
                access,
                request_id=request_id,
                value=requisitions.QuoteInput(**body.model_dump()),
                request_key=idempotency_key,
            )
        )
