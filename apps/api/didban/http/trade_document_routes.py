"""HTTP entry points for warehouse movement and invoice drafts linked to orders."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import DecimalInput, ISODate, RequestKey
from didban.tax import invoices
from didban.trade import documents, orders

router = APIRouter(
    prefix="/api/companies/{company_id}/trade/{kind}/orders/{order_id}/documents/{document_type}",
    tags=["trade documents"],
)


class DocumentMatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_line_id: uuid.UUID
    quantity: DecimalInput


class DocumentLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_line_id: uuid.UUID
    quantity: DecimalInput
    unit_price_irr: DecimalInput | None = None
    unit_price_currency: DecimalInput | None = None
    lot_id: uuid.UUID | None = None
    matches: list[DocumentMatchRequest] = Field(
        default_factory=list, max_length=documents.MAX_MATCHES_PER_LINE
    )

    def draft_line(self) -> documents.LineInput:
        return documents.LineInput(
            order_line_id=self.order_line_id,
            quantity=self.quantity,
            unit_price_irr=self.unit_price_irr,
            unit_price_currency=self.unit_price_currency,
            lot_id=self.lot_id,
            matches=tuple(documents.MatchInput(**match.model_dump()) for match in self.matches),
        )


class InvoiceCostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cost_date: ISODate
    counterparty_id: uuid.UUID | None = None
    basis: Literal["value", "quantity", "weight"] = "value"
    amount_irr: str = Field(strict=True, pattern=r"^[0-9]{1,24}$")
    reference: str = Field(min_length=1, max_length=120)


class DocumentDraftFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_date: ISODate
    warehouse_id: uuid.UUID
    currency_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    rate_effective_date: ISODate | None = None
    rate_version: int | None = Field(default=None, ge=1)
    rate_irr: str | None = Field(
        default=None, strict=True, pattern=r"^[0-9]{1,20}(\.[0-9]{1,10})?$"
    )
    rate_source: str | None = Field(default=None, min_length=1, max_length=120)

    costs: list[InvoiceCostRequest] = Field(default_factory=list, max_length=20)

    def draft_fields(self, lines: tuple[documents.LineInput, ...]) -> documents.DraftInput:
        return documents.DraftInput(
            document_date=self.document_date,
            warehouse_id=self.warehouse_id,
            lines=lines,
            currency_code=self.currency_code,
            rate_effective_date=self.rate_effective_date,
            rate_version=self.rate_version,
            rate_irr=Decimal(self.rate_irr) if self.rate_irr is not None else None,
            rate_source=self.rate_source,
            costs=tuple(documents.InvoiceCostInput(**cost.model_dump()) for cost in self.costs),
        )


class CreateTradeDocumentRequest(DocumentDraftFields):
    lines: list[DocumentLineRequest] = Field(min_length=1, max_length=orders.MAX_LINES)

    def draft(self) -> documents.DraftInput:
        return self.draft_fields(tuple(line.draft_line() for line in self.lines))


class DirectInvoiceLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    quantity: DecimalInput
    unit_price_irr: DecimalInput | None = None
    unit_price_currency: DecimalInput | None = None
    unit_discount: DecimalInput | None = None
    asset_category_id: uuid.UUID | None = None

    def draft_line(self) -> documents.LineInput:
        return documents.LineInput(
            self.item_id, self.quantity, self.unit_price_irr, self.unit_price_currency,
            unit_discount=self.unit_discount,
            asset_category_id=self.asset_category_id,
        )


class DirectInvoiceRequest(DocumentDraftFields):
    warehouse_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    counterparty_id: uuid.UUID
    lines: list[DirectInvoiceLineRequest] = Field(min_length=1, max_length=orders.MAX_LINES)

    def draft(self) -> documents.DraftInput:
        return self.draft_fields(tuple(line.draft_line() for line in self.lines))


class DocumentMatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    document_line_id: uuid.UUID
    quantity: str


class DocumentLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    order_line_id: uuid.UUID
    item_name: str
    unit: str
    quantity: str
    unit_price_irr: str | None
    unit_price_currency: str | None
    unit_discount: str | None = None
    asset_category_id: uuid.UUID | None = None
    assets_registered: bool = False
    order_unit_price_irr: str
    lot_id: uuid.UUID | None
    matches: list[DocumentMatchOut]
    available_match_quantity: str | None = None


class TradeDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_type: documents.DocumentType
    number: str | None = None
    document_date: date
    warehouse_id: uuid.UUID | None
    warehouse_name: str
    branch_id: uuid.UUID | None
    version: int
    status: documents.DocumentStatus
    currency_code: str | None
    rate_effective_date: date | None
    rate_version: int | None
    rate_irr: str | None
    rate_source: str | None
    original_currency_amount: str | None
    created_at: datetime
    lines: list[DocumentLineOut]


@router.get("", response_model=list[TradeDocumentOut])
def list_trade_documents(
    company_id: uuid.UUID,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    actor: CurrentActor,
    warehouse_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TradeDocumentOut]:
    with company_scope(actor, company_id) as (session, access):
        records = documents.list_documents(
            session,
            access,
            kind=kind,
            order_id=order_id,
            document_type=document_type,
            limit=limit,
            offset=offset,
            warehouse_id=warehouse_id,
        )
        return [TradeDocumentOut.model_validate(record) for record in records]


@router.post("", response_model=TradeDocumentOut, status_code=status.HTTP_201_CREATED)
def create_trade_document(
    company_id: uuid.UUID,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    body: CreateTradeDocumentRequest,
    idempotency_key: RequestKey,
    actor: CurrentActor,
) -> TradeDocumentOut:
    with company_scope(actor, company_id) as (session, access):
        record = documents.create_draft(
            session,
            access,
            kind=kind,
            order_id=order_id,
            document_type=document_type,
            request_key=idempotency_key,
            draft=body.draft(),
        )
        return TradeDocumentOut.model_validate(record)


@router.get("/{document_id}", response_model=TradeDocumentOut)
def read_trade_document(
    company_id: uuid.UUID,
    kind: orders.OrderKind,
    order_id: uuid.UUID,
    document_type: documents.DocumentType,
    document_id: uuid.UUID,
    actor: CurrentActor,
) -> TradeDocumentOut:
    with company_scope(actor, company_id) as (session, access):
        record = documents.document_detail(
            session,
            access,
            kind=kind,
            order_id=order_id,
            document_type=document_type,
            document_id=document_id,
        )
        return TradeDocumentOut.model_validate(record)


register_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/{kind}/invoice-register",
    tags=["trade documents"],
)


@register_router.get("")
def list_invoice_register(
    company_id: uuid.UUID, kind: orders.OrderKind, actor: CurrentActor,
    returns: bool = False,
    services: bool = False,
    assets_only: bool = False,
    exclude_assets: bool = False,
    return_sources: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 51,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[documents.RegisterRow]:
    with company_scope(actor, company_id) as (session, access):
        return documents.list_invoice_register(
            session, access, kind=kind, returns=returns, services=services,
            limit=limit, offset=offset, assets_only=assets_only,
            exclude_assets=exclude_assets, return_sources=return_sources,
        )


direct_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/{kind}/direct-invoices",
    tags=["trade documents"],
)


class DirectInvoiceOut(BaseModel):
    order_id: uuid.UUID
    invoice: TradeDocumentOut


@direct_router.post("", status_code=201)
def create_direct_invoice(
    company_id: uuid.UUID, kind: orders.OrderKind, body: DirectInvoiceRequest,
    idempotency_key: RequestKey, actor: CurrentActor,
) -> DirectInvoiceOut:
    with company_scope(actor, company_id) as (session, access):
        order_id, record = documents.create_direct_invoice(
            session, access, kind=kind, branch_id=body.branch_id,
            counterparty_id=body.counterparty_id, request_key=idempotency_key, draft=body.draft(),
        )
        return DirectInvoiceOut(order_id=order_id, invoice=TradeDocumentOut.model_validate(record))


class PurchaseDraftVatLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    quantity: DecimalInput
    unit_price_irr: DecimalInput
    unit_discount: DecimalInput | None = None

    def draft_line(self) -> documents.LineInput:
        return documents.LineInput(
            self.item_id, self.quantity, self.unit_price_irr, unit_discount=self.unit_discount,
        )


class PurchaseDraftVatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_date: ISODate
    lines: list[PurchaseDraftVatLine] = Field(min_length=1, max_length=orders.MAX_LINES)


purchase_draft_router = APIRouter(
    prefix="/api/companies/{company_id}/trade/purchase/direct-invoice-vat",
    tags=["trade documents"],
)


@purchase_draft_router.post("")
def preview_direct_purchase_vat(
    company_id: uuid.UUID, body: PurchaseDraftVatRequest, actor: CurrentActor,
) -> invoices.PurchaseDraftVat:
    with company_scope(actor, company_id) as (session, access):
        return invoices.preview_purchase_draft(
            session, access, body.document_date, tuple(line.draft_line() for line in body.lines),
        )


ROUTERS: tuple[APIRouter, ...] = (router, register_router, direct_router, purchase_draft_router)
