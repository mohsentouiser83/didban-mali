from datetime import date
from typing import Literal

from fastapi import APIRouter, Query, Request

from .. import inventory_service as service
from .. import stocktaking_service as stocktaking
from .. import warehouse_voucher_service as vouchers
from ..http import C, access, expected, mutate
from ..inventory_schemas import (
    InventoryDraftInput,
    InventoryItemInput,
    InventoryTransferInput,
    InventoryUnitInput,
    InventoryUnitsResponse,
    ItemWarehouseInput,
    ItemWarehousesResponse,
    NrvAdjustmentDraftInput,
    NrvAssessmentInput,
    OpeningStockInput,
    StockAdjustmentInput,
    StocktakingInput,
    StocktakingList,
    StocktakingOptions,
    StocktakingSheetResponse,
    UpdateInventoryItemInput,
    UpdateWarehouseInput,
    WarehouseInput,
    WarehouseIssueInput,
    WarehouseReceiptInput,
    WarehouseVoucherList,
    WarehouseVoucherOptions,
)

router = APIRouter()
P = C + "/accounting/inventory"


@router.get(P)
def summary(company_id: str, request: Request, as_of: date | None = None):
    with access(request, company_id) as (db, user, _member):
        return service.summary(db, company_id, user, as_of=as_of)


@router.get(P + "/units", response_model=InventoryUnitsResponse)
def units(company_id: str, request: Request):
    with access(request, company_id) as (db, _user, member):
        return service.list_units(db, company_id, member)


@router.post(P + "/units", status_code=201, response_model=InventoryUnitInput, response_model_exclude_none=True)
def add_unit(company_id: str, data: InventoryUnitInput, request: Request):
    return mutate(
        request, company_id, data.model_dump(), "write",
        lambda db, user: service.add_unit(
            db, company_id, user, data.name, parent_id=data.parent_id, parent_name=data.parent_name
        ),
    )


@router.post(P + "/items", status_code=201)
def add_item(company_id: str, data: InventoryItemInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request, company_id, payload, "read", lambda db, user: service.add_item(db, company_id, user, payload)
    )


@router.patch(P + "/items/{item_id}")
def update_item(company_id: str, item_id: str, data: UpdateInventoryItemInput, request: Request):
    payload = {k: v for k, v in data.model_dump().items() if v is not None}
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.update_item(db, company_id, user, item_id, payload, expected(request)),
    )


@router.delete(P + "/items/{item_id}")
def delete_item(company_id: str, item_id: str, request: Request):
    version = expected(request) if "if-match" in request.headers else None
    return mutate(
        request,
        company_id,
        {"version": version} if version is not None else {},
        "read",
        lambda db, user: service.delete_item(db, company_id, user, item_id, version),
    )


@router.post(P + "/warehouses", status_code=201)
def add_warehouse(company_id: str, data: WarehouseInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.add_warehouse(db, company_id, user, payload),
    )


@router.patch(P + "/warehouses/{warehouse_id}")
def update_warehouse(company_id: str, warehouse_id: str, data: UpdateWarehouseInput, request: Request):
    payload = {k: v for k, v in data.model_dump().items() if v is not None}
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.update_warehouse(
            db, company_id, user, warehouse_id, payload, expected(request)
        ),
    )


@router.get(P + "/items/{item_id}/warehouses", response_model=ItemWarehousesResponse)
def list_item_warehouses(company_id: str, item_id: str, request: Request):
    with access(request, company_id) as (db, _user, member):
        return service.list_item_warehouses(db, company_id, member, item_id)


@router.post(P + "/items/{item_id}/warehouses", response_model=ItemWarehouseInput)
def link_item_warehouse(company_id: str, item_id: str, data: ItemWarehouseInput, request: Request):
    return mutate(
        request, company_id, data.model_dump(), "write",
        lambda db, user: service.link_item_warehouse(db, company_id, user, item_id, data.warehouse_id),
    )


@router.delete(P + "/warehouses/{warehouse_id}")
def delete_warehouse(company_id: str, warehouse_id: str, request: Request):
    version = expected(request) if "if-match" in request.headers else None
    return mutate(
        request,
        company_id,
        {"version": version} if version is not None else {},
        "read",
        lambda db, user: service.delete_warehouse(db, company_id, user, warehouse_id, version),
    )


@router.post(P + "/drafts", status_code=201)
def create_draft(company_id: str, data: InventoryDraftInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_draft(db, company_id, user, payload),
    )


@router.post(P + "/opening-drafts", status_code=201)
def create_opening_draft(company_id: str, data: OpeningStockInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_opening_stock_draft(db, company_id, user, payload),
    )


@router.post(P + "/transfer-drafts", status_code=201)
def create_transfer_draft(company_id: str, data: InventoryTransferInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_transfer_draft(db, company_id, user, payload),
    )


@router.post(P + "/adjustment-drafts", status_code=201)
def create_adjustment_draft(company_id: str, data: StockAdjustmentInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_adjustment_draft(db, company_id, user, payload),
    )


@router.get(P + "/voucher-options", response_model=WarehouseVoucherOptions)
def voucher_options(company_id: str, request: Request):
    with access(request, company_id) as (db, user, member):
        return vouchers.voucher_options(db, company_id, user, member)


@router.get(P + "/vouchers/{direction}", response_model=WarehouseVoucherList)
def list_vouchers(
    company_id: str,
    direction: Literal["receipts", "issues"],
    request: Request,
    limit: int = Query(25, ge=1, le=100),
    cursor: str | None = None,
):
    with access(request, company_id) as (db, _user, _member):
        return vouchers.list_vouchers(db, company_id, direction, limit, cursor)


@router.post(P + "/vouchers/receipts", status_code=201)
def create_receipt(company_id: str, data: WarehouseReceiptInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request, company_id, payload, "write",
        lambda db, user: vouchers.create_voucher(db, company_id, user, "warehouse_receipt", payload),
    )


@router.post(P + "/vouchers/issues", status_code=201)
def create_issue(company_id: str, data: WarehouseIssueInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request, company_id, payload, "write",
        lambda db, user: vouchers.create_voucher(db, company_id, user, "warehouse_issue", payload),
    )


@router.get(P + "/stocktaking/options", response_model=StocktakingOptions)
def get_stocktaking_options(company_id: str, request: Request):
    with access(request, company_id) as (db, user, member):
        return stocktaking.stocktaking_options(db, company_id, user, member)


@router.get(P + "/stocktaking/sheet", response_model=StocktakingSheetResponse)
def get_stocktaking_sheet(
    company_id: str,
    warehouse_id: str,
    request: Request,
    as_of: date | None = None,
):
    with access(request, company_id) as (db, _user, _member):
        return stocktaking.stocktaking_sheet(db, company_id, warehouse_id, as_of or date.today())


@router.get(P + "/stocktaking", response_model=StocktakingList)
def list_stocktaking(
    company_id: str,
    request: Request,
    limit: int = Query(25, ge=1, le=100),
    cursor: str | None = None,
):
    with access(request, company_id) as (db, _user, _member):
        return stocktaking.list_stocktaking(db, company_id, limit, cursor)


@router.post(P + "/stocktaking", status_code=201)
def create_stocktaking(company_id: str, data: StocktakingInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request, company_id, payload, "write",
        lambda db, user: stocktaking.create_stocktaking(db, company_id, user, payload),
    )


@router.get(P + "/kardex")
def get_kardex(
    company_id: str,
    request: Request,
    warehouse_id: str | None = None,
    item_id: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
):
    with access(request, company_id) as (db, user, _member):
        return service.kardex(
            db,
            company_id,
            user,
            warehouse_id=warehouse_id,
            item_id=item_id,
            start_date=start_date,
            end_date=end_date,
        )

@router.get(P + "/cardex")
def cardex(
    company_id: str,
    request: Request,
    item_id: str | None = None,
    warehouse_id: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    kind: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    with access(request, company_id) as (db, user, _member):
        return service.cardex(
            db,
            company_id,
            user,
            item_id=item_id,
            warehouse_id=warehouse_id,
            from_date=from_date,
            to_date=to_date,
            kind=kind,
            limit=limit,
            offset=offset,
        )


@router.get(P + "/valuation")
def valuation(company_id: str, request: Request, as_of: date | None = None):
    with access(request, company_id) as (db, user, _member):
        return service.valuation_report(db, company_id, user, as_of=as_of)


@router.get(P + "/profit")
def profit_report(
    company_id: str,
    request: Request,
    from_date: date | None = None,
    to_date: date | None = None,
):
    with access(request, company_id) as (db, user, _member):
        return service.item_profit_report(db, company_id, user, from_date=from_date, to_date=to_date)


@router.get(P + "/nrv-assessment")
def get_nrv_assessment(company_id: str, request: Request, as_of: date | None = None):
    with access(request, company_id) as (db, user, _member):
        return service.assess_nrv(db, company_id, user, as_of=as_of)


@router.post(P + "/nrv-assessment")
def post_nrv_assessment(company_id: str, data: NrvAssessmentInput, request: Request):
    with access(request, company_id) as (db, user, _member):
        return service.assess_nrv(
            db,
            company_id,
            user,
            as_of=data.as_of,
            market_prices=[item.model_dump() for item in data.items],
        )


@router.post(P + "/nrv-draft", status_code=201)
def create_nrv_draft(company_id: str, data: NrvAdjustmentDraftInput, request: Request):
    payload = data.model_dump()
    return mutate(
        request,
        company_id,
        payload,
        "read",
        lambda db, user: service.create_nrv_adjustment_draft(db, company_id, user, payload),
    )
