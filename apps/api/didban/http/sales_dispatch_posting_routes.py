"""Prepare and approve the journal attached to a commercial sales dispatch."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.receipt_posting_routes import Version
from didban.http.security import CurrentActor
from didban.ledger.journal_inputs import Side
from didban.trade import documents, sales_dispatch_posting

router = APIRouter(
    prefix="/api/companies/{company_id}/trade/sale/orders/{order_id}"
    "/documents/movement/{document_id}/posting",
    tags=["sales dispatch posting"],
)

Evidence = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        min_length=1,
        max_length=sales_dispatch_posting.MAX_EVIDENCE,
    ),
]


class PrepareSalesDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None
    control_confirmed: Literal[True]
    control_evidence: Evidence
    contract_confirmed: Literal[True]
    contract_evidence: Evidence
    no_vat_confirmed: Literal[True]
    vat_basis: Evidence
    margin_exception_reason: Evidence | None = None

    @field_validator("control_confirmed", "contract_confirmed", "no_vat_confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value: object) -> bool:
        if value is not True:
            raise ValueError("explicit confirmation is required")
        return value

    def review(self) -> sales_dispatch_posting.PreparationInput:
        return sales_dispatch_posting.PreparationInput(**self.model_dump())


class PostSalesDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class SalesDispatchLayerOut(BaseModel):
    received_on: date
    quantity: str
    cost_irr: str


class SalesDispatchInvoiceMatchOut(BaseModel):
    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    quantity: str
    relieved_irr: str
    discount_irr: str = "0"


class SalesDispatchLineOut(BaseModel):
    dispatch_line_id: uuid.UUID
    item_name: str
    unit: str
    quantity: str
    revenue_irr: str
    cost_irr: str
    layers: list[SalesDispatchLayerOut]
    invoice_matches: list[SalesDispatchInvoiceMatchOut] = Field(default_factory=list)


class SalesDispatchEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_code: str
    account_title: str
    side: Side
    amount_irr: str


class SalesDispatchPostingOut(BaseModel):
    number: str | None = None
    model_config = ConfigDict(from_attributes=True)

    dispatch_id: uuid.UUID
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    status: documents.DocumentStatus
    customer_name: str
    control_evidence: str
    contract_evidence: str
    vat_basis: str
    revenue_irr: str
    cost_irr: str
    billed_irr: str
    unbilled_irr: str | None
    posted_at: datetime | None
    lines: list[SalesDispatchLineOut]
    entries: list[SalesDispatchEntryOut]
    margin_review: sales_dispatch_posting.MarginReview | None = None


@router.get("", response_model=SalesDispatchPostingOut | None)
def get_sales_dispatch_posting(
    company_id: uuid.UUID, order_id: uuid.UUID, document_id: uuid.UUID, actor: CurrentActor
) -> SalesDispatchPostingOut | None:
    with company_scope(actor, company_id) as (session, access):
        record = sales_dispatch_posting.get_posting(
            session, access, order_id=order_id, dispatch_id=document_id
        )
        return SalesDispatchPostingOut.model_validate(record) if record is not None else None


@router.put("", response_model=SalesDispatchPostingOut)
def prepare_sales_dispatch_posting(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PrepareSalesDispatchRequest,
    actor: CurrentActor,
) -> SalesDispatchPostingOut:
    with company_scope(actor, company_id) as (session, access):
        record = sales_dispatch_posting.prepare(
            session, access, order_id=order_id, dispatch_id=document_id, review=body.review()
        )
        return SalesDispatchPostingOut.model_validate(record)


@router.post("/post", response_model=SalesDispatchPostingOut)
def post_sales_dispatch_journal(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PostSalesDispatchRequest,
    actor: CurrentActor,
) -> SalesDispatchPostingOut:
    with company_scope(actor, company_id) as (session, access):
        record = sales_dispatch_posting.post(
            session,
            access,
            order_id=order_id,
            dispatch_id=document_id,
            version=body.version,
            approved_digest=body.digest,
        )
        return SalesDispatchPostingOut.model_validate(record)


ROUTERS: tuple[APIRouter, ...] = (router,)
