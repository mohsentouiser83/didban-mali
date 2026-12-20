"""Read-only inventory balances, cardex, and landed-cost report routes."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.workbook_routes import XLSX_RESPONSE, workbook_file
from didban.inventory import reports
from didban.inventory.ledger import StockState
from didban.workbooks import exports

router = APIRouter(tags=["inventory reports"])
ISODate = Annotated[date | None, Query()]


class CostLineOut(BaseModel):
    receipt_line_id: uuid.UUID
    layer_id: uuid.UUID
    basis_amount: str
    allocated_irr: str
    remaining_share_irr: str
    consumed_share_irr: str


class CostImpactOut(BaseModel):
    cost_id: uuid.UUID
    reference: str
    cost_date: date
    basis: str
    amount_irr: str
    allocated_irr: str
    remaining_irr: str
    consumed_irr: str
    status: str
    lines: list[CostLineOut]


class StockPositionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    lot_id: uuid.UUID | None
    stock_state: StockState


class StockBalanceOut(StockPositionOut):
    ownership: str
    quantity: Decimal
    reserved_quantity: Decimal
    sellable_quantity: Decimal
    value_irr: Decimal


class StockWatchOut(StockPositionOut):
    quantity: Decimal
    expires_on: date | None
    last_inbound_on: date | None
    last_sale_on: date | None
    sold_in_window: Decimal
    expiry_status: Literal["expired", "expiring", "dated", "unknown"]
    idle: bool


class CardexOut(StockPositionOut):
    entry_id: uuid.UUID
    posting_sequence: int | None
    document_date: date
    movement_kind: str
    direction: str
    source_kind: str
    source_document_id: uuid.UUID
    source_line_id: uuid.UUID
    journal_id: uuid.UUID | None
    quantity: Decimal
    value_irr: Decimal
    quantity_balance: Decimal
    value_balance_irr: Decimal


class StockDocumentOut(StockPositionOut):
    id: uuid.UUID
    document_type: reports.InventoryDocumentType
    document_date: date
    direction: Literal["in", "out"]
    source_document_id: uuid.UUID
    source_line_id: uuid.UUID
    journal_id: uuid.UUID | None
    quantity: Decimal
    value_irr: Decimal
    ownership: str


def _stock_filters(
    item_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    branch_id: uuid.UUID | None = None,
    lot_id: uuid.UUID | None = None,
    stock_state: StockState | None = None,
) -> reports.StockFilters:
    return reports.StockFilters(
        item_id=item_id, warehouse_id=warehouse_id, branch_id=branch_id,
        lot_id=lot_id, stock_state=stock_state,
    )


StockQuery = Annotated[reports.StockFilters, Depends(_stock_filters)]


@router.get(
    "/api/companies/{company_id}/inventory/purchase-costs/{cost_id}/impact",
    response_model=CostImpactOut,
)
def cost_impact(company_id: uuid.UUID, cost_id: uuid.UUID, actor: CurrentActor) -> CostImpactOut:
    with company_scope(actor, company_id) as (session, access):
        impact = reports.cost_impact(session, access, cost_id)
        output_lines = [
            CostLineOut(
                receipt_line_id=line["receipt_line_id"],
                layer_id=line["layer_id"],
                basis_amount=str(line["basis_amount"]),
                allocated_irr=str(line["allocated_irr"]),
                remaining_share_irr=str(line["remaining_share_irr"]),
                consumed_share_irr=str(line["consumed_share_irr"]),
            )
            for line in impact.lines
        ]
        return CostImpactOut(
            cost_id=impact.cost_id,
            reference=impact.reference,
            cost_date=impact.cost_date,
            basis=impact.basis,
            amount_irr=str(impact.amount_irr),
            allocated_irr=str(impact.allocated_irr),
            remaining_irr=str(impact.remaining_irr),
            consumed_irr=str(impact.consumed_irr),
            status=impact.status,
            lines=output_lines,
        )


@router.get(
    "/api/companies/{company_id}/inventory/stock-documents", response_model=list[StockDocumentOut]
)
def stock_documents(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: StockQuery,
    direction: Literal["in", "out"],
    document_type: reports.InventoryDocumentType | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[StockDocumentOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            StockDocumentOut.model_validate(
                {
                    **{
                        name: getattr(row, name)
                        for name in StockDocumentOut.model_fields
                        if name != "document_type"
                    },
                    "document_type": kind,
                }
            )
            for row, kind in reports.stock_documents(
                session,
                access,
                direction=direction,
                document_type=document_type,
                filters=filters,
                limit=limit,
                offset=offset,
            )
        ]


@router.get("/api/companies/{company_id}/inventory/balances", response_model=list[StockBalanceOut])
def stock_balances(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: StockQuery,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[StockBalanceOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = reports.stock_balances(session, access, filters=filters, limit=limit, offset=offset)
        return [StockBalanceOut.model_validate(row) for row in rows]


@router.get(
    "/api/companies/{company_id}/inventory/warehouse-totals", response_model=list[StockBalanceOut]
)
def warehouse_totals(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: StockQuery,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[StockBalanceOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = reports.warehouse_totals(
            session, access, filters=filters, limit=limit, offset=offset
        )
        return [StockBalanceOut.model_validate(row) for row in rows]


@router.get("/api/companies/{company_id}/inventory/stock-watch")
def stock_watch(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: StockQuery,
    as_of: Annotated[date, Query()],
    idle_days: Annotated[int, Query(ge=1)],
    expiry_days: Annotated[int, Query(ge=0)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    alert: reports.StockWatchAlert | None = None,
) -> list[StockWatchOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = reports.stock_watch(
            session, access, filters=filters, as_of=as_of, idle_days=idle_days,
            expiry_days=expiry_days, limit=limit, offset=offset, alert=alert,
        )
        return [StockWatchOut.model_validate(row) for row in rows]


@router.get("/api/companies/{company_id}/inventory/cardex", response_model=list[CardexOut])
def cardex(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: StockQuery,
    start_date: ISODate = None,
    end_date: ISODate = None,
) -> list[CardexOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = reports.stock_cardex(
            session,
            access,
            filters=filters,
            start_date=start_date,
            end_date=end_date,
        )
        return [CardexOut.model_validate(row) for row in rows]


@router.get(
    "/api/companies/{company_id}/exports/purchase-costs",
    response_class=Response,
    responses=XLSX_RESPONSE,
)
def export_purchase_costs(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: StockQuery,
    start_date: ISODate = None,
    end_date: ISODate = None,
) -> Response:
    with company_scope(actor, company_id) as (session, access):
        access.require("reports", "export")
        rows = reports.stock_cardex(
            session, access, filters=filters, start_date=start_date, end_date=end_date
        )
        table = exports.ExportTable(
            columns=(
                "ترتیب ثبت", "تاریخ", "نوع گردش", "جهت", "شناسه کالا", "شناسه انبار",
                "شناسه شعبه", "شناسه بچ", "وضعیت موجودی", "شناسه سند", "شناسه سطر",
                "مقدار", "ارزش گردش (ریال)", "مانده مقدار کالا", "مانده ارزش کالا (ریال)",
            ),
            rows=(
                (
                    row.posting_sequence, row.document_date, row.movement_kind, row.direction,
                    row.item_id, row.warehouse_id, row.branch_id, row.lot_id, row.stock_state,
                    row.source_document_id, row.source_line_id, row.quantity, row.value_irr,
                    row.quantity_balance, row.value_balance_irr,
                )
                for row in rows
            ),
            basis=(("منبع", "دفتر گردش و تعدیلات بهای موجودی"),),
        )
        return workbook_file("didban-inventory-cardex.xlsx", exports.xlsx(table))


ROUTERS: tuple[APIRouter, ...] = (router,)
