"""Prepare and approve the journal attached to a matched supplier invoice."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from didban.http.access_routes import company_scope
from didban.http.journal_routes import LinkedCostJournalOut
from didban.http.receipt_posting_routes import PostReceiptPostingRequest, Version
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import DecimalInput, ISODate, RequestKey
from didban.ledger.journal_inputs import Side
from didban.trade import documents, invoice_posting

router = APIRouter(
    prefix="/api/companies/{company_id}/trade/purchase/orders/{order_id}"
    "/documents/invoice/{document_id}/posting",
    tags=["purchase invoice posting"],
)

InvoiceReference = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=invoice_posting.MAX_REFERENCE
    ),
]
VatBasis = Annotated[
    str,
    StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=invoice_posting.MAX_VAT_BASIS
    ),
]


class PrepareInvoicePostingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None
    invoice_reference: InvoiceReference
    no_vat_confirmed: StrictBool
    vat_basis: VatBasis
    due_date: ISODate | None = None

    expected_vat_irr: DecimalInput | None = None
    expected_vat_original: Annotated[
        str, Field(strict=True, pattern=r"^[0-9]{1,20}(\.[0-9]{1,10})?$")
    ] | None = None
    recoverable_vat_confirmed: StrictBool = False
    nonrecoverable_vat_confirmed: StrictBool = False
    nonrecoverable_vat_line_ids: tuple[uuid.UUID, ...] = ()

    def review(self) -> invoice_posting.PreparationInput:
        amount = self.expected_vat_irr
        return invoice_posting.PreparationInput(
            **self.model_dump(exclude={"expected_vat_irr", "expected_vat_original"}),
            expected_vat_irr=Decimal(amount) if amount is not None else None,
            expected_vat_original=(Decimal(self.expected_vat_original)
                                   if self.expected_vat_original is not None else None),
        )


class InvoicePostingMatchOut(BaseModel):
    receipt_id: uuid.UUID
    receipt_line_id: uuid.UUID
    quantity: str
    cleared_irr: str


class InvoicePostingLineOut(BaseModel):
    invoice_line_id: uuid.UUID
    asset_category_id: uuid.UUID | None = None
    item_name: str
    unit: str
    quantity: str
    net_irr: str
    matches: list[InvoicePostingMatchOut]


class InvoicePostingEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_code: str
    account_title: str
    side: Side
    amount_irr: str


class InvoicePostingOut(BaseModel):
    number: str | None = None
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    status: documents.DocumentStatus
    supplier_name: str
    invoice_reference: str
    vat_basis: str
    due_date: date | None
    payable_irr: str
    vat_irr: str | None
    vat_original_amount: str | None = None
    nonrecoverable_vat_irr: str | None = None
    nonrecoverable_vat_line_ids: tuple[uuid.UUID, ...] = ()
    outstanding_irr: str | None
    currency_code: str | None = None
    original_amount: str | None = None
    open_original_amount: str | None = None
    rate_irr: str | None = None
    rate_source: str | None = None
    rate_version: str | None = None
    rate_effective_date: str | None = None
    posted_at: datetime | None
    lines: list[InvoicePostingLineOut]
    entries: list[InvoicePostingEntryOut]
    linked_cost_journals: list[LinkedCostJournalOut] = Field(default_factory=list)


class WithdrawInvoiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    reason: Annotated[str, StringConstraints(min_length=1, max_length=500)]


class InvoiceWithdrawalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    reason: str
    withdrawn_by: uuid.UUID
    withdrawn_at: datetime


@router.get("/match-review")
def review_invoice_matches(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    actor: CurrentActor,
) -> invoice_posting.MatchReview:
    with company_scope(actor, company_id) as (session, access):
        return invoice_posting.match_review(
            session,
            access,
            order_id=order_id,
            invoice_id=document_id,
        )


@router.post("/withdraw")
def withdraw_invoice(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: WithdrawInvoiceRequest,
    actor: CurrentActor,
) -> InvoiceWithdrawalOut:
    with company_scope(actor, company_id) as (session, access):
        record = invoice_posting.withdraw(
            session,
            access,
            order_id=order_id,
            invoice_id=document_id,
            version=body.version,
            reason=body.reason,
        )
        return InvoiceWithdrawalOut.model_validate(record)


@router.get("", response_model=InvoicePostingOut | None)
def get_invoice_posting(
    company_id: uuid.UUID, order_id: uuid.UUID, document_id: uuid.UUID, actor: CurrentActor
) -> InvoicePostingOut | None:
    with company_scope(actor, company_id) as (session, access):
        record = invoice_posting.get_posting(
            session, access, order_id=order_id, invoice_id=document_id
        )
        return InvoicePostingOut.model_validate(record) if record is not None else None


@router.put("", response_model=InvoicePostingOut)
def prepare_invoice_posting(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PrepareInvoicePostingRequest,
    actor: CurrentActor,
) -> InvoicePostingOut:
    with company_scope(actor, company_id) as (session, access):
        record = invoice_posting.prepare(
            session, access, order_id=order_id, invoice_id=document_id, review=body.review()
        )
        return InvoicePostingOut.model_validate(record)


@router.post("/post", response_model=InvoicePostingOut)
def post_invoice_journal(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PostReceiptPostingRequest,
    actor: CurrentActor,
) -> InvoicePostingOut:
    with company_scope(actor, company_id) as (session, access):
        record = invoice_posting.post(
            session,
            access,
            order_id=order_id,
            invoice_id=document_id,
            version=body.version,
            approved_digest=body.digest,
        )
        return InvoicePostingOut.model_validate(record)


service_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/purchase/service-invoices",
    tags=["service purchase invoices"],
)


class ServiceLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: uuid.UUID
    quantity: DecimalInput
    unit_price_irr: DecimalInput | None = None
    unit_price_currency: DecimalInput | None = None
    account_id: uuid.UUID


class ServiceInvoiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_date: ISODate
    branch_id: uuid.UUID | None = None
    supplier_id: uuid.UUID
    lines: list[ServiceLineRequest] = Field(min_length=1, max_length=100)
    review: PrepareInvoicePostingRequest
    currency_code: str | None = None
    rate_effective_date: ISODate | None = None
    rate_version: int | None = Field(default=None, ge=1)
    rate_irr: str | None = Field(default=None, pattern=r"^[0-9]{1,20}(\.[0-9]{1,10})?$")
    rate_source: str | None = None


class ServiceInvoiceOut(BaseModel):
    order_id: uuid.UUID
    posting: InvoicePostingOut


@service_router.post("", status_code=201)
def create_service_invoice(
    company_id: uuid.UUID,
    actor: CurrentActor,
    body: ServiceInvoiceRequest,
    idempotency_key: RequestKey,
) -> ServiceInvoiceOut:
    with company_scope(actor, company_id) as (session, access):
        order_id, posting = invoice_posting.create_service_invoice(
            session,
            access,
            request_key=idempotency_key,
            day=body.document_date,
            branch_id=body.branch_id,
            supplier_id=body.supplier_id,
            lines=tuple(
                invoice_posting.ServiceLineInput(**line.model_dump()) for line in body.lines
            ),
            review=body.review.review(),
            currency=documents.DraftInput(
                body.document_date,
                None,
                (),
                body.currency_code,
                body.rate_effective_date,
                body.rate_version,
                Decimal(body.rate_irr) if body.rate_irr else None,
                body.rate_source,
            ),
        )
        return ServiceInvoiceOut(
            order_id=order_id, posting=InvoicePostingOut.model_validate(posting)
        )


ROUTERS: tuple[APIRouter, ...] = (router, service_router)
