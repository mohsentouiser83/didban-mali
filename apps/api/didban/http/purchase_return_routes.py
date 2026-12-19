"""Purchase return creation and exact-version posting."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, LinkedCostJournalOut
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import DecimalInput, ISODate, RequestKey
from didban.trade import purchase_returns

router = APIRouter(
    prefix="/api/companies/{company_id}/stage2/purchase-returns",
    tags=["purchase returns"],
)
Version = Annotated[int, Field(strict=True, ge=1)]


class CreatePurchaseReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    receipt_line_id: uuid.UUID
    document_date: ISODate
    quantity: DecimalInput
    reference: str = Field(min_length=1, max_length=120)
    return_evidence: str = Field(min_length=1, max_length=500)


class PreparePurchaseReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None = None
    supplier_claim_account_id: uuid.UUID | None = None
    landed_expense_account_id: uuid.UUID | None = None
    landed_claim_account_id: uuid.UUID | None = None
    landed_claim_counterparty_id: uuid.UUID | None = None
    landed_claim_irr: int = Field(default=0, ge=0, lt=10**24)
    landed_evidence: str = Field(default="", max_length=500)
    linked_freight_irr: int = Field(default=0, ge=0, lt=10**24)
    linked_claim_irr: int = Field(default=0, ge=0, lt=10**24)
    price_difference_account_id: uuid.UUID | None = None
    linked_vat_reallocation_irr: int | None = Field(default=None, gt=-(10**24), lt=10**24)
    linked_evidence: str = Field(default="", max_length=500)


class PostPurchaseReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class PurchaseReturnOut(BaseModel):
    id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    receipt_line_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    supplier_id: uuid.UUID
    document_date: date
    reference: str
    quantity: Decimal
    return_evidence: str
    status: str
    return_version: int
    journal_id: uuid.UUID | None = None
    journal_number: str | None = None
    version: int | None = None
    digest: str | None = None
    payable_reduction_irr: str | None = None
    supplier_claim_irr: str | None = None
    inventory_cost_irr: str | None = None
    landed_expense_irr: str | None = None
    landed_claim_irr: str | None = None
    vat_irr: str | None = None
    nonrecoverable_vat_irr: str | None = None
    vat_cost_reallocation_irr: str | None = None
    linked_freight_expense_irr: str | None = None
    linked_freight_claim_irr: str | None = None
    price_difference_irr: str | None = None
    linked_cost_journals: list[LinkedCostJournalOut] = Field(default_factory=list)
    posted_at: datetime | None = None

    @classmethod
    def from_record(cls, record: purchase_returns.ReturnRecord) -> PurchaseReturnOut:
        source, line, journal = record.source, record.line, record.journal
        operation = (journal.revision.operation or {}) if journal else {}
        return cls(
            id=source.id,
            invoice_id=source.source_purchase_invoice_id,
            invoice_line_id=line.source_line_id,
            receipt_line_id=line.receipt_line_id,
            warehouse_id=source.warehouse_id,
            branch_id=source.branch_id,
            supplier_id=source.counterparty_id,
            document_date=source.document_date,
            reference=source.reference,
            quantity=line.quantity,
            return_evidence=line.inspection_evidence,
            status=source.status,
            return_version=source.version,
            journal_id=journal.id if journal else None,
            journal_number=journal.journal.number if journal else None,
            version=journal.version if journal else None,
            digest=journal.digest if journal else None,
            payable_reduction_irr=operation.get("payable_reduction_irr"),
            supplier_claim_irr=operation.get("supplier_claim_irr"),
            inventory_cost_irr=operation.get("inventory_cost_irr"),
            landed_expense_irr=operation.get("landed_expense_irr"),
            landed_claim_irr=operation.get("landed_claim_irr"),
            vat_irr=operation.get("vat_irr"),
            nonrecoverable_vat_irr=operation.get("nonrecoverable_vat_irr"),
            vat_cost_reallocation_irr=operation.get("vat_cost_reallocation_irr"),
            linked_freight_expense_irr=operation.get("linked_freight_expense_irr"),
            linked_freight_claim_irr=operation.get("linked_freight_claim_irr"),
            price_difference_irr=operation.get("price_difference_irr"),
            linked_cost_journals=operation.get("linked_cost_journals", []),
            posted_at=source.posted_at,
        )


@router.get("")
def list_returns_for_invoice(
    company_id: uuid.UUID,
    invoice_id: uuid.UUID,
    actor: CurrentActor,
) -> list[PurchaseReturnOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            PurchaseReturnOut.from_record(record)
            for record in purchase_returns.list_for_invoice(session, access, invoice_id)
        ]


@router.post("", status_code=201)
def create_purchase_return(
    company_id: uuid.UUID,
    body: CreatePurchaseReturnRequest,
    idempotency_key: RequestKey,
    actor: CurrentActor,
) -> PurchaseReturnOut:
    with company_scope(actor, company_id) as (session, access):
        return PurchaseReturnOut.from_record(
            purchase_returns.create(
                session,
                access,
                value=purchase_returns.ReturnInput(**body.model_dump()),
                request_key=idempotency_key,
            )
        )


@router.get("/{return_id}")
def read_purchase_return(
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    actor: CurrentActor,
) -> PurchaseReturnOut:
    with company_scope(actor, company_id) as (session, access):
        return PurchaseReturnOut.from_record(purchase_returns.get(session, access, return_id))


@router.put("/{return_id}/posting")
def prepare_purchase_return(
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    body: PreparePurchaseReturnRequest,
    actor: CurrentActor,
) -> PurchaseReturnOut:
    with company_scope(actor, company_id) as (session, access):
        return PurchaseReturnOut.from_record(
            purchase_returns.prepare(
                session,
                access,
                return_id=return_id,
                version=body.version,
                supplier_claim_account_id=body.supplier_claim_account_id,
                disposition=purchase_returns.LandedDisposition(
                    body.landed_expense_account_id,
                    body.landed_claim_account_id,
                    body.landed_claim_counterparty_id,
                    body.landed_claim_irr,
                    body.landed_evidence,
                    body.linked_freight_irr,
                    body.linked_claim_irr,
                    body.price_difference_account_id,
                    body.linked_vat_reallocation_irr,
                    body.linked_evidence,
                ),
            )
        )


@router.post("/{return_id}/posting/post")
def post_purchase_return(
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    body: PostPurchaseReturnRequest,
    actor: CurrentActor,
) -> PurchaseReturnOut:
    with company_scope(actor, company_id) as (session, access):
        return PurchaseReturnOut.from_record(
            purchase_returns.post(
                session,
                access,
                return_id=return_id,
                version=body.version,
                approved_digest=body.digest,
            )
        )
