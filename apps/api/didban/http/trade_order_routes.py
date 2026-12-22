"""HTTP entry points for company purchase and sales order drafts."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Header, Query, status
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest
from didban.http.security import CurrentActor
from didban.trade import orders, purchase_orders, purchase_workflow, sales_credit, sales_quotes

router = APIRouter(prefix="/api/companies/{company_id}/trade/{kind}/orders", tags=["trade orders"])
purchase_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/purchase/orders", tags=["purchase order approval"]
)
workflow_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/purchase/workflow", tags=["purchase workflow"]
)
sales_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/sale/orders", tags=["sales order approval"]
)
quote_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/sale/quotes", tags=["sales quotes"]
)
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


class QuantitySourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit: str | None = Field(default=None, max_length=40)
    quantity: DecimalInput
    barcode: str | None = Field(default=None, min_length=1, max_length=64)


class OrderLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    quantity: DecimalInput
    unit_price_irr: DecimalInput
    price_rule_id: uuid.UUID | None = None


class OrderDraftLineRequest(OrderLineRequest):
    quantity_source: QuantitySourceRequest | None = None


class CreateOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_date: ISODate
    branch_id: uuid.UUID | None = None
    counterparty_id: uuid.UUID
    lines: list[OrderDraftLineRequest] = Field(min_length=1, max_length=orders.MAX_LINES)
    sales_channel_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None

    def draft(self) -> orders.OrderDraftInput:
        return orders.OrderDraftInput(
            order_date=self.order_date,
            branch_id=self.branch_id,
            counterparty_id=self.counterparty_id,
            lines=tuple(
                orders.OrderLineInput(
                    **line.model_dump(exclude={"quantity_source"}),
                    quantity_source=orders.QuantitySource(**line.quantity_source.model_dump())
                    if line.quantity_source
                    else None,
                )
                for line in self.lines
            ),
            sales_channel_id=self.sales_channel_id,
            contract_id=self.contract_id,
            project_id=self.project_id,
            cost_center_id=self.cost_center_id,
        )


class OrderSummaryOut(BaseModel):
    number: str | None = None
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
    sales_channel_id: uuid.UUID | None = None
    sales_channel_name: str | None = None
    contract_id: uuid.UUID | None = None
    contract_version: int | None = None
    workbook_import_id: uuid.UUID | None = None
    workbook_import_version: int | None = None
    workbook_reference: str | None = None
    project_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None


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
    price_rule_id: uuid.UUID | None
    quantity_evidence: dict[str, str | int | None] | None = None


class OrderOut(OrderSummaryOut):
    lines: list[OrderLineOut]

    @classmethod
    def from_record(cls, record: orders.OrderRecord) -> OrderOut:
        summary = OrderSummaryOut.model_validate(record.summary)
        lines = [OrderLineOut.model_validate(line) for line in record.lines]
        return cls(**summary.model_dump(), lines=lines)


class PurchaseOrderApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    digest: Digest
    warehouse_id: uuid.UUID
    expected_receipt_date: ISODate
    exception_reason: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
        | None
    ) = None
    exception_budget_digest: Digest | None = None


class ApprovedDeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    warehouse_id: uuid.UUID
    expected_receipt_date: date
    approved_by: uuid.UUID
    approved_at: datetime


class PurchaseCommitmentLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_line_id: uuid.UUID
    item_id: uuid.UUID
    ordered_quantity: Decimal
    received_quantity: Decimal
    remaining_quantity: Decimal
    remaining_value_irr: Decimal


class PurchaseBudgetDecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    budget_id: uuid.UUID
    budget_version: int
    actual_irr: Decimal
    committed_irr: Decimal
    order_commitment_irr: Decimal
    available_after_irr: Decimal
    exception_reason: str | None


class PurchaseBudgetAssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    budget_id: uuid.UUID
    project_id: uuid.UUID | None
    cost_center_id: uuid.UUID | None
    budget_version: int
    overrun_policy: str
    actual_irr: Decimal
    committed_irr: Decimal
    order_commitment_irr: Decimal
    available_after_irr: Decimal
    exceeds_limit: bool


class PurchaseOrderApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: uuid.UUID
    version: int
    digest: str
    approval: ApprovedDeliveryOut | None
    lines: list[PurchaseCommitmentLineOut]
    remaining_value_irr: Decimal
    budget_decision: PurchaseBudgetDecisionOut | None
    budget_decisions: list[PurchaseBudgetDecisionOut]
    budget_assessments: list[PurchaseBudgetAssessmentOut]
    exception_budget_digest: Digest | None


class SalesOrderApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    digest: Digest
    exception_reason: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
        | None
    ) = None


class SalesOrderApprovalOut(BaseModel):
    order_id: uuid.UUID
    version: int
    digest: str
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    exception_reason: str | None
    credit_basis: dict[str, str | int | None] | None


@sales_router.get("/{order_id}/approval")
def get_sales_order_approval(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    actor: CurrentActor,
) -> SalesOrderApprovalOut:
    with company_scope(actor, company_id) as (session, access):
        order, saved = sales_credit.approval_details(session, access, order_id)
        return SalesOrderApprovalOut(
            order_id=order.id,
            version=order.version,
            digest=sales_credit.review_digest(order),
            approved_by=saved.approved_by if saved else None,
            approved_at=saved.approved_at if saved else None,
            exception_reason=(
                saved.exception_reason if saved and access.branch_scope == "all" else None
            ),
            credit_basis=saved.basis if saved and access.branch_scope == "all" else None,
        )


@sales_router.post("/{order_id}/approve")
def approve_sales_order(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    body: SalesOrderApproveRequest,
    actor: CurrentActor,
) -> SalesOrderApprovalOut:
    with company_scope(actor, company_id) as (session, access):
        order, saved = sales_credit.approve(
            session,
            access,
            order_id=order_id,
            version=body.version,
            approved_digest=body.digest,
            exception_reason=body.exception_reason,
        )
        return SalesOrderApprovalOut(
            order_id=order.id,
            version=order.version,
            digest=sales_credit.review_digest(order),
            approved_by=saved.approved_by,
            approved_at=saved.approved_at,
            exception_reason=saved.exception_reason if access.branch_scope == "all" else None,
            credit_basis=saved.basis if access.branch_scope == "all" else None,
        )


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


@purchase_router.get("/{order_id}/approval")
def purchase_order_approval(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    actor: CurrentActor,
) -> PurchaseOrderApprovalOut:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        record = purchase_orders.get(session, access, order_id)
        return PurchaseOrderApprovalOut.model_validate(record)


@purchase_router.post("/{order_id}/approve")
def approve_purchase_order(
    company_id: uuid.UUID,
    order_id: uuid.UUID,
    body: PurchaseOrderApproveRequest,
    actor: CurrentActor,
) -> PurchaseOrderApprovalOut:
    with company_scope(actor, company_id) as (session, access):
        record = purchase_orders.approve(
            session,
            access,
            order_id=order_id,
            value=purchase_orders.ApprovalInput(**body.model_dump()),
        )
        return PurchaseOrderApprovalOut.model_validate(record)


class CreateQuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quoted_on: ISODate
    valid_until: ISODate
    branch_id: uuid.UUID | None = None
    customer_id: uuid.UUID
    lines: list[OrderLineRequest] = Field(min_length=1, max_length=orders.MAX_LINES)


class AcceptQuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    digest: Digest
    order_date: ISODate
    acceptance_evidence: str = Field(min_length=1, max_length=500)
    sales_channel_id: uuid.UUID | None = None


class QuoteOut(BaseModel):
    number: str | None = None
    id: uuid.UUID
    quoted_on: date
    valid_until: date
    branch_id: uuid.UUID | None
    customer_id: uuid.UUID
    lines: list[OrderLineRequest]
    digest: str
    order_id: uuid.UUID | None
    acceptance_evidence: str | None

    @classmethod
    def from_record(cls, record: sales_quotes.QuoteRecord) -> QuoteOut:
        quote, conversion = record.quote, record.conversion
        return cls(
            id=quote.id,
            number=record.number,
            quoted_on=quote.quoted_on,
            valid_until=quote.valid_until,
            branch_id=quote.branch_id,
            customer_id=quote.customer_id,
            lines=[OrderLineRequest.model_validate(line) for line in quote.lines],
            digest=quote.digest,
            order_id=conversion.order_id if conversion is not None else None,
            acceptance_evidence=conversion.acceptance_evidence if conversion is not None else None,
        )


@quote_router.post("", status_code=201)
def create_sales_quote(
    company_id: uuid.UUID,
    body: CreateQuoteRequest,
    request_key: RequestKey,
    actor: CurrentActor,
) -> QuoteOut:
    with company_scope(actor, company_id) as (session, access):
        value = sales_quotes.QuoteInput(
            body.quoted_on,
            body.valid_until,
            body.branch_id,
            body.customer_id,
            tuple(orders.OrderLineInput(**line.model_dump()) for line in body.lines),
        )
        return QuoteOut.from_record(
            sales_quotes.create(
                session,
                access,
                value=value,
                request_key=request_key,
            )
        )


@quote_router.get("")
def list_sales_quotes(
    company_id: uuid.UUID,
    actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[QuoteOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            QuoteOut.from_record(record)
            for record in sales_quotes.list_quotes(session, access, limit=limit, offset=offset)
        ]


@quote_router.get("/{quote_id}")
def get_sales_quote(company_id: uuid.UUID, quote_id: uuid.UUID, actor: CurrentActor) -> QuoteOut:
    with company_scope(actor, company_id) as (session, access):
        return QuoteOut.from_record(sales_quotes.get(session, access, quote_id))


@quote_router.post("/{quote_id}/convert")
def convert_sales_quote(
    company_id: uuid.UUID,
    quote_id: uuid.UUID,
    body: AcceptQuoteRequest,
    actor: CurrentActor,
) -> QuoteOut:
    with company_scope(actor, company_id) as (session, access):
        return QuoteOut.from_record(
            sales_quotes.convert(
                session,
                access,
                quote_id=quote_id,
                approved_digest=body.digest,
                order_date=body.order_date,
                acceptance_evidence=body.acceptance_evidence,
                sales_channel_id=body.sales_channel_id,
            )
        )


@workflow_router.get("")
def list_purchase_workflow(
    company_id: uuid.UUID,
    actor: CurrentActor,
    status: purchase_workflow.WorkflowStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 26,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[purchase_workflow.PurchaseWorkflowRow]:
    with company_scope(actor, company_id) as (session, access):
        return purchase_workflow.list_workflow(
            session, access, status=status, limit=limit, offset=offset,
        )


ROUTERS: tuple[APIRouter, ...] = (
    router, purchase_router, sales_router, quote_router, workflow_router,
)
