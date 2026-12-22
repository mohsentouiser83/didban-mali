"""Prepare and approve the journal attached to a customer invoice."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, field_validator

from didban.http.access_routes import company_scope
from didban.http.receipt_posting_routes import PostReceiptPostingRequest, Version
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import DecimalInput, ISODate
from didban.ledger.journal_inputs import Side
from didban.trade import documents, sales_discounts, sales_invoice_posting

router = APIRouter(
    prefix="/api/companies/{company_id}/trade/sale/orders/{order_id}"
    "/documents/invoice/{document_id}/posting",
    tags=["sales invoice posting"],
)

InvoiceReference = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        min_length=1,
        max_length=sales_invoice_posting.MAX_REFERENCE,
    ),
]
Evidence = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        min_length=1,
        max_length=sales_invoice_posting.MAX_EVIDENCE,
    ),
]
DiscountAmount = Annotated[str, Field(strict=True, pattern=sales_discounts.AMOUNT_PATTERN)]


class LineDiscountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_line_id: uuid.UUID
    amount_irr: DiscountAmount


class DiscountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_irr: DiscountAmount = "0"
    lines: list[LineDiscountRequest] = Field(default_factory=list, max_length=100)
    evidence: Evidence | None = None

    def review(self) -> sales_discounts.DiscountInput:
        return sales_discounts.DiscountInput(
            invoice_irr=self.invoice_irr,
            lines=tuple(sales_discounts.LineDiscount(**line.model_dump()) for line in self.lines),
            evidence=self.evidence,
        )


class PrepareSalesInvoicePostingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None
    invoice_reference: InvoiceReference
    entitlement_confirmed: Literal[True]
    entitlement_evidence: Evidence
    no_vat_confirmed: StrictBool
    vat_basis: Evidence
    due_date: ISODate | None = None
    billing_timing: sales_invoice_posting.BillingTiming = "after_delivery"
    delivery_obligation_evidence: Evidence | None = None
    discount: DiscountRequest | None = None
    expected_vat_irr: DecimalInput | None = None

    @field_validator("entitlement_confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value: object) -> bool:
        if value is not True:
            raise ValueError("explicit confirmation is required")
        return value

    def review(self) -> sales_invoice_posting.PreparationInput:
        amount = self.expected_vat_irr
        return sales_invoice_posting.PreparationInput(
            **self.model_dump(exclude={"discount", "expected_vat_irr"}),
            discount=self.discount.review() if self.discount is not None else None,
            expected_vat_irr=Decimal(amount) if amount is not None else None,
        )


class SalesInvoicePostingMatchOut(BaseModel):
    dispatch_id: uuid.UUID
    dispatch_line_id: uuid.UUID
    quantity: str
    cleared_irr: str
    discount_irr: str = "0"


class SalesInvoicePostingLineOut(BaseModel):
    invoice_line_id: uuid.UUID
    item_name: str
    unit: str
    quantity: str
    net_irr: str
    matches: list[SalesInvoicePostingMatchOut]
    gross_irr: str | None = None
    line_discount_irr: str = "0"
    invoice_discount_irr: str = "0"
    net_original_amount: str | None = None
    line_discount_original_amount: str | None = None
    invoice_discount_original_amount: str | None = None


class SalesInvoicePostingEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_code: str
    account_title: str
    side: Side
    amount_irr: str


class SalesInvoicePostingOut(BaseModel):
    number: str | None = None
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    status: documents.DocumentStatus
    customer_name: str
    invoice_reference: str
    entitlement_evidence: str
    vat_basis: str
    due_date: date | None
    billing_timing: sales_invoice_posting.BillingTiming
    delivery_obligation_evidence: str | None
    undelivered_irr: str | None
    receivable_irr: str
    vat_irr: str | None
    outstanding_irr: str | None
    posted_at: datetime | None
    lines: list[SalesInvoicePostingLineOut]
    entries: list[SalesInvoicePostingEntryOut]
    discount_evidence: str | None
    receivable_original_amount: str | None


@router.get("", response_model=SalesInvoicePostingOut | None)
def get_invoice_posting(
    company_id: uuid.UUID, order_id: uuid.UUID, document_id: uuid.UUID, actor: CurrentActor
) -> SalesInvoicePostingOut | None:
    with company_scope(actor, company_id) as (session, access):
        record = sales_invoice_posting.get_posting(
            session, access, order_id=order_id, invoice_id=document_id
        )
        return SalesInvoicePostingOut.model_validate(record) if record is not None else None


@router.put("", response_model=SalesInvoicePostingOut)
def prepare_invoice_posting(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PrepareSalesInvoicePostingRequest,
    actor: CurrentActor,
) -> SalesInvoicePostingOut:
    with company_scope(actor, company_id) as (session, access):
        record = sales_invoice_posting.prepare(
            session, access, order_id=order_id, invoice_id=document_id, review=body.review()
        )
        return SalesInvoicePostingOut.model_validate(record)


@router.post("/post", response_model=SalesInvoicePostingOut)
def post_invoice_journal(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PostReceiptPostingRequest,
    actor: CurrentActor,
) -> SalesInvoicePostingOut:
    with company_scope(actor, company_id) as (session, access):
        record = sales_invoice_posting.post(
            session,
            access,
            order_id=order_id,
            invoice_id=document_id,
            version=body.version,
            approved_digest=body.digest,
        )
        return SalesInvoicePostingOut.model_validate(record)


ROUTERS: tuple[APIRouter, ...] = (router,)
