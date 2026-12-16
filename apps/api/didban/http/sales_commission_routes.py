"""Approval and assessment of contractual sales commissions."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import ISODate
from didban.trade import sales_commissions as commissions

terms_router = APIRouter(
    prefix="/api/companies/{company_id}/stage2/contracts/{contract_id}/commission-terms",
    tags=["sales commissions"],
)
invoice_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/sale/orders/{order_id}/documents/invoice"
    "/{invoice_id}/commission",
    tags=["sales commissions"],
)


class CommissionTermRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: int = Field(strict=True, ge=1)
    payee_id: uuid.UUID
    liability_account_id: uuid.UUID
    rate_percent: Decimal = Field(gt=0, le=100, decimal_places=4)
    evidence: str = Field(min_length=1, max_length=240)


class CommissionTermOut(CommissionTermRequest):
    model_config = ConfigDict(from_attributes=True)

    contract_id: uuid.UUID
    approved_by: uuid.UUID
    approved_at: datetime


class CommissionPreviewOut(BaseModel):
    invoice_id: uuid.UUID
    contract_id: uuid.UUID
    contract_version: int
    payee_id: uuid.UUID
    as_of: date
    rate_percent: str
    net_irr: str
    accrued_irr: str
    change_irr: str
    terms_evidence: str
    deliveries: list[tuple[uuid.UUID, uuid.UUID, str]]
    returns: list[tuple[uuid.UUID, str]]
    prior_journals: list[uuid.UUID]
    digest: Digest


class CommissionPrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: ISODate
    digest: Digest


class CommissionPostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    digest: Digest


@terms_router.put("")
def approve_commission_term(
    company_id: uuid.UUID,
    contract_id: uuid.UUID,
    body: CommissionTermRequest,
    actor: CurrentActor,
) -> CommissionTermOut:
    with company_scope(actor, company_id) as (session, access):
        return CommissionTermOut.model_validate(
            commissions.set_term(
                session,
                access,
                contract_id,
                commissions.TermInput(**body.model_dump()),
            )
        )


@invoice_router.get("")
def preview_invoice_commission(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    as_of: ISODate,
    actor: CurrentActor,
) -> CommissionPreviewOut:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return CommissionPreviewOut.model_validate(
            commissions.preview(session, access, order_id, invoice_id, as_of)
        )


@invoice_router.post("", status_code=201)
def prepare_invoice_commission(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    body: CommissionPrepareRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            commissions.prepare(
                session,
                access,
                order_id,
                invoice_id,
                body.as_of,
                body.digest,
            )
        )


@invoice_router.post("/{journal_id}/post")
def post_invoice_commission(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    invoice_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: CommissionPostRequest,
    actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(
            commissions.post(
                session,
                access,
                order_id,
                invoice_id,
                journal_id,
                body.version,
                body.digest,
            )
        )


ROUTERS = (terms_router, invoice_router)
