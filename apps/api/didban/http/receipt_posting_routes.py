"""Prepare and approve the journal attached to a commercial purchase receipt."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.security import CurrentActor
from didban.inventory import purchase_transit
from didban.ledger.journal_inputs import Side
from didban.trade import documents, orders, receipt_posting

router = APIRouter(
    prefix="/api/companies/{company_id}/trade/purchase/orders/{order_id}"
    "/documents/movement/{document_id}/posting",
    tags=["purchase receipt posting"],
)

Evidence = Annotated[
    str,
    StringConstraints(
        strict=True,
        strip_whitespace=True,
        min_length=1,
        max_length=receipt_posting.MAX_EVIDENCE_LENGTH,
    ),
]
WholeRial = Annotated[str, Field(strict=True, pattern=receipt_posting.VALUE_PATTERN)]
Version = Annotated[int, Field(strict=True, ge=1)]


class ReceiptValueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    receipt_line_id: uuid.UUID
    value_irr: WholeRial


class PrepareReceiptPostingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None
    control_confirmed: Literal[True]
    in_transit: bool = False
    control_evidence: Evidence
    cost_evidence: Evidence
    lines: list[ReceiptValueRequest] = Field(min_length=1, max_length=orders.MAX_LINES)

    @field_validator("control_confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value: object) -> bool:
        if value is not True:
            raise ValueError("confirm control has passed")
        return value

    def review(self) -> receipt_posting.PreparationInput:
        return receipt_posting.PreparationInput(
            version=self.version,
            in_transit=self.in_transit,
            control_confirmed=self.control_confirmed,
            control_evidence=self.control_evidence,
            cost_evidence=self.cost_evidence,
            lines=tuple(
                receipt_posting.LineInputValue(line.receipt_line_id, line.value_irr)
                for line in self.lines
            ),
        )


class PostReceiptPostingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class ReceiptValuationOut(BaseModel):
    receipt_line_id: uuid.UUID
    item_name: str
    unit: str
    quantity: str
    value_irr: str


class ReceiptEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_code: str
    account_title: str
    side: Side
    amount_irr: str


class ReceiptPostingOut(BaseModel):
    number: str | None = None
    model_config = ConfigDict(from_attributes=True)

    receipt_id: uuid.UUID
    journal_id: uuid.UUID
    journal_number: str | None
    version: int
    digest: str
    status: documents.DocumentStatus
    control_evidence: str
    cost_evidence: str
    total_irr: str
    lines: list[ReceiptValuationOut]
    entries: list[ReceiptEntryOut]
    posted_at: datetime | None
    in_transit: bool


class TransitArrivalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    arrival_id: uuid.UUID
    receipt_line_id: uuid.UUID
    document_date: date
    quantity: Decimal = Field(gt=0)
    evidence: Evidence


class TransitArrivalOut(BaseModel):
    journal: JournalOut
    arrival_id: uuid.UUID
    receipt_line_id: uuid.UUID
    quantity: str
    value_irr: str
    physical_evidence: str


def _arrival_out(record) -> TransitArrivalOut:
    return TransitArrivalOut(
        journal=journal_out(record),
        **{
            key: record.revision.operation[key]
            for key in (
                "arrival_id",
                "receipt_line_id",
                "quantity",
                "value_irr",
                "physical_evidence",
            )
        },
    )


@router.get("/arrivals", response_model=list[TransitArrivalOut])
def list_arrivals(
    company_id: uuid.UUID, order_id: uuid.UUID, document_id: uuid.UUID, actor: CurrentActor
):
    with company_scope(actor, company_id) as (session, access):
        return [
            _arrival_out(row)
            for row in purchase_transit.list_arrivals(session, access, order_id, document_id)
        ]


@router.post("/arrivals", response_model=TransitArrivalOut)
def prepare_arrival(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: TransitArrivalRequest,
    actor: CurrentActor,
):
    with company_scope(actor, company_id) as (session, access):
        return _arrival_out(
            purchase_transit.prepare(
                session,
                access,
                order_id,
                document_id,
                purchase_transit.ArrivalInput(**body.model_dump()),
            )
        )


@router.post("/arrivals/{journal_id}/post", response_model=TransitArrivalOut)
def post_arrival(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: PostReceiptPostingRequest,
    actor: CurrentActor,
):
    with company_scope(actor, company_id) as (session, access):
        return _arrival_out(
            purchase_transit.post(
                session, access, order_id, document_id, journal_id, body.version, body.digest
            )
        )


@router.get("", response_model=ReceiptPostingOut | None)
def get_receipt_posting(
    company_id: uuid.UUID, order_id: uuid.UUID, document_id: uuid.UUID, actor: CurrentActor
) -> ReceiptPostingOut | None:
    with company_scope(actor, company_id) as (session, access):
        record = receipt_posting.get_posting(
            session, access, order_id=order_id, receipt_id=document_id
        )
        return ReceiptPostingOut.model_validate(record) if record is not None else None


@router.put("", response_model=ReceiptPostingOut)
def prepare_receipt_posting(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PrepareReceiptPostingRequest,
    actor: CurrentActor,
) -> ReceiptPostingOut:
    with company_scope(actor, company_id) as (session, access):
        record = receipt_posting.prepare(
            session, access, order_id=order_id, receipt_id=document_id, review=body.review()
        )
        return ReceiptPostingOut.model_validate(record)


@router.post("/post", response_model=ReceiptPostingOut)
def post_receipt_journal(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    document_id: uuid.UUID,
    body: PostReceiptPostingRequest,
    actor: CurrentActor,
) -> ReceiptPostingOut:
    with company_scope(actor, company_id) as (session, access):
        record = receipt_posting.post(
            session,
            access,
            order_id=order_id,
            receipt_id=document_id,
            version=body.version,
            approved_digest=body.digest,
        )
        return ReceiptPostingOut.model_validate(record)


ROUTERS: tuple[APIRouter, ...] = (router,)
