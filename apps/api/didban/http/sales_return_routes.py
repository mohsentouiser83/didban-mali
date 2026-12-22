"""Commercial sales return creation and exact-version posting."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import DecimalInput, ISODate, RequestKey
from didban.settlement.foreign_credits import CreditBalance
from didban.trade import sales_returns

router = APIRouter(
    prefix="/api/companies/{company_id}/stage2/sales-returns", tags=["sales returns"]
)
Version = Annotated[int, Field(strict=True, ge=1)]


class CreateSalesReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    dispatch_line_id: uuid.UUID
    document_date: ISODate
    quantity: DecimalInput
    reference: str = Field(min_length=1, max_length=120)
    stock_state: sales_returns.ReturnStockState
    inspection_evidence: str = Field(min_length=1, max_length=500)


class PrepareSalesReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version | None = None
    customer_credit_account_id: uuid.UUID | None = None


class PostSalesReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Version
    digest: Digest


class SalesReturnOut(BaseModel):
    number: str | None = None
    id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_line_id: uuid.UUID
    dispatch_line_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    customer_id: uuid.UUID
    document_date: date
    reference: str
    quantity: Decimal
    stock_state: sales_returns.ReturnStockState
    inspection_evidence: str
    status: str
    return_version: int
    journal_id: uuid.UUID | None = None
    journal_number: str | None = None
    version: int | None = None
    digest: str | None = None
    receivable_reduction_irr: str | None = None
    customer_credit_irr: str | None = None
    restored_cost_irr: str | None = None
    vat_irr: str | None = None
    currency_code: str | None = None
    original_amount: str | None = None
    original_sale_value_irr: str | None = None
    carrying_rate_irr: str | None = None
    credit_original_amount: str | None = None
    credit_rate_irr: str | None = None
    credit_rate_source: str | None = None
    credit_rate_version: int | None = None
    posted_at: datetime | None = None

    @classmethod
    def from_record(cls, record: sales_returns.ReturnRecord) -> SalesReturnOut:
        source, line, journal = record.source, record.line, record.journal
        operation = (journal.revision.operation or {}) if journal else {}
        return cls(
            id=source.id,
            invoice_id=source.source_invoice_id,
            invoice_line_id=line.source_line_id,
            dispatch_line_id=line.dispatch_line_id,
            warehouse_id=source.warehouse_id,
            branch_id=source.branch_id,
            customer_id=source.counterparty_id,
            document_date=source.document_date,
            reference=source.reference,
            quantity=line.quantity,
            stock_state=line.stock_state,
            inspection_evidence=line.inspection_evidence,
            status=source.status,
            return_version=source.version,
            journal_id=journal.id if journal else None,
            journal_number=journal.journal.number if journal else None,
            number=(journal.journal.approval or {}).get("source_number") if journal else None,
            version=journal.version if journal else None,
            digest=journal.digest if journal else None,
            receivable_reduction_irr=operation.get("receivable_reduction_irr"),
            customer_credit_irr=operation.get("customer_credit_irr"),
            restored_cost_irr=operation.get("restored_cost_irr"),
            vat_irr=operation.get("vat_irr"),
            currency_code=operation.get("currency_code"),
            original_amount=operation.get("original_amount"),
            original_sale_value_irr=operation.get("original_sale_value_irr"),
            carrying_rate_irr=operation.get("carrying_rate_irr"),
            credit_original_amount=operation.get("credit_original_amount"),
            credit_rate_irr=operation.get("credit_rate_irr"),
            credit_rate_source=operation.get("credit_rate_source"),
            credit_rate_version=operation.get("credit_rate_version"),
            posted_at=source.posted_at,
        )


@router.get("")
def list_returns_for_invoice(
    company_id: uuid.UUID, invoice_id: uuid.UUID, actor: CurrentActor,
) -> list[SalesReturnOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            SalesReturnOut.from_record(record)
            for record in sales_returns.list_for_invoice(session, access, invoice_id)
        ]


@router.post("", status_code=201)
def create_sales_return(
    company_id: uuid.UUID,
    body: CreateSalesReturnRequest,
    idempotency_key: RequestKey,
    actor: CurrentActor,
) -> SalesReturnOut:
    with company_scope(actor, company_id) as (session, access):
        return SalesReturnOut.from_record(
            sales_returns.create(
                session,
                access,
                value=sales_returns.ReturnInput(**body.model_dump()),
                request_key=idempotency_key,
            )
        )


@router.get("/{return_id}")
def read_sales_return(
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    actor: CurrentActor,
) -> SalesReturnOut:
    with company_scope(actor, company_id) as (session, access):
        return SalesReturnOut.from_record(sales_returns.get(session, access, return_id))


@router.get("/{return_id}/foreign-credit")
def read_foreign_credit(
    company_id: uuid.UUID, return_id: uuid.UUID, as_of: ISODate, actor: CurrentActor,
) -> CreditBalance:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return sales_returns.foreign_credit_balance(session, access, return_id, as_of)


@router.put("/{return_id}/posting")
def prepare_sales_return(
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    body: PrepareSalesReturnRequest,
    actor: CurrentActor,
) -> SalesReturnOut:
    with company_scope(actor, company_id) as (session, access):
        return SalesReturnOut.from_record(
            sales_returns.prepare(
                session,
                access,
                return_id=return_id,
                version=body.version,
                customer_credit_account_id=body.customer_credit_account_id,
            )
        )


@router.post("/{return_id}/posting/post")
def post_sales_return(
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    body: PostSalesReturnRequest,
    actor: CurrentActor,
) -> SalesReturnOut:
    with company_scope(actor, company_id) as (session, access):
        return SalesReturnOut.from_record(
            sales_returns.post(
                session,
                access,
                return_id=return_id,
                version=body.version,
                approved_digest=body.digest,
            )
        )
