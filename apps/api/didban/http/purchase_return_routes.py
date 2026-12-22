"""Purchase return creation and exact-version posting."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from didban.errors import InvalidInputError
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, LinkedCostJournalOut
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import DecimalInput, ISODate, RequestKey
from didban.settlement.foreign_credits import CreditBalance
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
    receipt_line_id: uuid.UUID | None = None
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
    credit_rate_date: ISODate | None = None
    credit_rate_version: int | None = Field(default=None, ge=1)
    credit_rate_irr: str | None = Field(default=None, pattern=r"^[0-9]{1,20}(\.[0-9]{1,10})?$")
    credit_rate_source: str | None = None


class PostPurchaseReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class PurchaseReturnOut(BaseModel):
    number: str | None = None
    id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    receipt_line_id: uuid.UUID | None
    warehouse_id: uuid.UUID | None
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
    service_cost_irr: str | None = None
    currency_code: str | None = None
    original_amount: str | None = None
    credit_original_amount: str | None = None
    credit_rate_irr: str | None = None
    credit_rate_date: date | None = None
    credit_rate_version: int | None = None
    credit_rate_source: str | None = None
    carrying_rate_irr: str | None = None
    vat_original_amount: str | None = None
    exchange_difference_irr: str | None = None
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
            number=(journal.journal.approval or {}).get("source_number") if journal else None,
            version=journal.version if journal else None,
            digest=journal.digest if journal else None,
            payable_reduction_irr=operation.get("payable_reduction_irr"),
            supplier_claim_irr=operation.get("supplier_claim_irr"),
            inventory_cost_irr=operation.get("inventory_cost_irr"),
            service_cost_irr=operation.get("service_cost_irr"),
            currency_code=operation.get("currency_code"),
            original_amount=operation.get("original_amount"),
            credit_original_amount=operation.get("credit_original_amount"),
            credit_rate_irr=operation.get("credit_rate_irr"),
            credit_rate_date=operation.get("credit_rate_date"),
            credit_rate_version=operation.get("credit_rate_version"),
            credit_rate_source=operation.get("credit_rate_source"),
            carrying_rate_irr=operation.get("carrying_rate_irr"),
            vat_original_amount=operation.get("vat_original_amount"),
            exchange_difference_irr=operation.get("exchange_difference_irr"),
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


@router.get("/{return_id}/foreign-credit")
def read_foreign_credit(
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    as_of: ISODate,
    actor: CurrentActor,
) -> CreditBalance:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return purchase_returns.foreign_credit_balance(session, access, return_id, as_of)


@router.put("/{return_id}/posting")
def prepare_purchase_return(
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    body: PreparePurchaseReturnRequest,
    actor: CurrentActor,
) -> PurchaseReturnOut:
    rate_fields = (
        body.credit_rate_date,
        body.credit_rate_version,
        body.credit_rate_irr,
        body.credit_rate_source,
    )
    if any(rate_fields) and not all(rate_fields):
        raise InvalidInputError(
            "complete the return rate evidence", field_name="credit_rate_version"
        )
    with company_scope(actor, company_id) as (session, access):
        return PurchaseReturnOut.from_record(
            purchase_returns.prepare(
                session,
                access,
                return_id=return_id,
                version=body.version,
                supplier_claim_account_id=body.supplier_claim_account_id,
                credit_rate=purchase_returns.ServiceCreditRate(
                    body.credit_rate_date,
                    body.credit_rate_version,
                    Decimal(body.credit_rate_irr),
                    body.credit_rate_source,
                )
                if all(
                    (
                        body.credit_rate_date,
                        body.credit_rate_version,
                        body.credit_rate_irr,
                        body.credit_rate_source,
                    )
                )
                else None,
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
