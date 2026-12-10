"""Inputs for the first single-item inventory workflow."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt

from .accounting_schemas import StrictInput


class InventoryUnitInput(StrictInput):
    name: str = Field(min_length=1, max_length=40)
    parent_id: str | None = Field(default=None, min_length=1, max_length=36)
    parent_name: str | None = Field(default=None, min_length=1, max_length=40)


class InventoryUnitNode(BaseModel):
    id: str | None = None
    name: str
    parent_id: str | None = None
    children: list["InventoryUnitNode"] = []


InventoryUnitNode.model_rebuild()


class InventoryUnitsResponse(BaseModel):
    items: list[str]
    tree: list[InventoryUnitNode]
    can_create: bool


class WarehouseInput(StrictInput):
    code: str | None = Field(default=None, min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=150)


class ItemWarehouseInput(StrictInput):
    warehouse_id: str = Field(min_length=1, max_length=36)


class ItemWarehousesResponse(BaseModel):
    warehouse_ids: list[str]
    can_link: bool


class UpdateWarehouseInput(StrictInput):
    code: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    active: bool | None = None


class InventoryItemInput(WarehouseInput):
    base_unit: str = Field(default="عدد", min_length=1, max_length=40)
    secondary_unit: str | None = Field(default=None, max_length=40)
    unit_conversion_factor: str | None = Field(default=None, max_length=40)
    item_kind: Literal["goods", "service"] = "goods"
    is_vat_subject: bool = False


class UpdateInventoryItemInput(UpdateWarehouseInput):
    base_unit: str | None = Field(default=None, min_length=1, max_length=40)
    secondary_unit: str | None = Field(default=None, max_length=40)
    unit_conversion_factor: str | None = Field(default=None, max_length=40)
    item_kind: Literal["goods", "service"] | None = None
    is_vat_subject: bool | None = None


class NrvItemPriceInput(StrictInput):
    item_id: str = Field(min_length=1, max_length=36)
    warehouse_id: str | None = Field(default=None, max_length=36)
    estimated_selling_price_irr: Annotated[str, Field(min_length=1, max_length=80)] | StrictInt
    estimated_selling_cost_irr: Annotated[str, Field(max_length=80)] | StrictInt = 0
    prior_write_down_irr: Annotated[str, Field(max_length=80)] | StrictInt = 0


class NrvAssessmentInput(StrictInput):
    as_of: date | None = None
    items: list[NrvItemPriceInput] = Field(default_factory=list, max_length=500)


class NrvAdjustmentDraftInput(StrictInput):
    period_id: str = Field(min_length=1, max_length=36)
    date: date
    as_of: date | None = None
    description: str = Field(min_length=1, max_length=500)
    items: list[NrvItemPriceInput] = Field(min_length=1, max_length=500)
    allowance_account_id: str | None = Field(default=None, min_length=1, max_length=36)
    expense_account_id: str | None = Field(default=None, min_length=1, max_length=36)
    recovery_account_id: str | None = Field(default=None, min_length=1, max_length=36)


class InventoryDraftInput(StrictInput):
    kind: Literal["purchase_goods", "sale_goods"]
    item_id: str = Field(min_length=1, max_length=36)
    warehouse_id: str = Field(min_length=1, max_length=36)
    quantity: StrictInt = Field(ge=1, le=1_000_000_000)
    unit_price: Annotated[str, Field(min_length=1, max_length=80)] | StrictInt
    unit: Literal["IRR", "TOMAN"]
    period_id: str = Field(min_length=1, max_length=36)
    date: date
    description: str = Field(min_length=1, max_length=500)
    source_reference: str | None = Field(default=None, max_length=120)
    party_id: str = Field(default="", max_length=100)
    counterparty_account_id: str | None = Field(default=None, max_length=36)
    revenue_account_id: str | None = Field(default=None, min_length=1, max_length=36)
    cost_account_id: str | None = Field(default=None, min_length=1, max_length=36)
    settlement_type: Literal["on_account", "cash", "mixed"] = "on_account"
    cash_amount: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    cheque_amount: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    on_account_amount: Annotated[str, Field(max_length=80)] | StrictInt | None = None
    cash_account_id: str | None = Field(default=None, max_length=36)
    cheque_account_id: str | None = Field(default=None, max_length=36)
    cheque_number: str | None = Field(default=None, max_length=100)
    cheque_due_date: date | None = None


class InventoryTransferInput(StrictInput):
    item_id: str = Field(min_length=1, max_length=36)
    source_warehouse_id: str = Field(min_length=1, max_length=36)
    destination_warehouse_id: str = Field(min_length=1, max_length=36)
    quantity: StrictInt = Field(ge=1, le=1_000_000_000)
    period_id: str = Field(min_length=1, max_length=36)
    date: date
    description: str = Field(min_length=1, max_length=500)
    source_reference: str | None = Field(default=None, max_length=120)


class StockAdjustmentInput(StrictInput):
    item_id: str = Field(min_length=1, max_length=36)
    warehouse_id: str = Field(min_length=1, max_length=36)
    counted_quantity: StrictInt = Field(ge=0, le=1_000_000_000)
    unit: Literal["IRR", "TOMAN"] = "IRR"
    unit_price: Annotated[str, Field(min_length=1, max_length=80)] | StrictInt | None = None
    period_id: str = Field(min_length=1, max_length=36)
    date: date
    description: str = Field(min_length=1, max_length=500)
    source_reference: str | None = Field(default=None, max_length=120)
    adjustment_account_id: str = Field(min_length=1, max_length=36)


class OpeningStockInput(StrictInput):
    item_id: str = Field(min_length=1, max_length=36)
    warehouse_id: str = Field(min_length=1, max_length=36)
    quantity: StrictInt = Field(ge=1, le=1_000_000_000)
    unit_price: Annotated[str, Field(min_length=1, max_length=80)] | StrictInt
    unit: Literal["IRR", "TOMAN"]
    period_id: str = Field(min_length=1, max_length=36)
    date: date
    description: str = Field(min_length=1, max_length=500)
    source_reference: str | None = Field(default=None, max_length=120)
    equity_account_id: str = Field(min_length=1, max_length=36)


class WarehouseVoucherLine(StrictInput):
    item_id: str = Field(min_length=1, max_length=36)
    quantity: StrictInt = Field(ge=1, le=1_000_000_000)
    unit_cost_irr: Annotated[str, Field(max_length=80)] | StrictInt | None = None


class WarehouseVoucherInput(StrictInput):
    warehouse_id: str = Field(min_length=1, max_length=36)
    period_id: str | None = Field(default=None, min_length=1, max_length=36)
    voucher_type: Literal[
        "purchase", "production", "consignment", "consumption", "waste", "return", "transfer", "other"
    ] = "other"
    date: date
    reference: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=500)


class WarehouseReceiptInput(WarehouseVoucherInput):
    items: list[WarehouseVoucherLine] = Field(min_length=1, max_length=100)


class WarehouseIssueInput(WarehouseVoucherInput):
    items: list[WarehouseVoucherLine] = Field(min_length=1, max_length=100)


class WarehouseVoucherRow(BaseModel):
    id: str
    draft_id: str | None = None
    source_reference: str
    date: date
    warehouse_name: str
    item_count: int
    reference: str
    description: str
    state: Literal["draft", "discarded", "posted", "reversed"]


class WarehouseVoucherList(BaseModel):
    items: list[WarehouseVoucherRow]
    next_cursor: str | None


class VoucherChoice(BaseModel):
    value: str
    label: str


class VoucherItemChoice(VoucherChoice):
    unit: str


class WarehouseVoucherOptions(BaseModel):
    can_create: bool
    items: list[VoucherItemChoice]
    warehouses: list[VoucherChoice]
    accounts: list[VoucherChoice]


class StocktakingLineInput(StrictInput):
    item_id: str = Field(min_length=1, max_length=64)
    counted_quantity: int = Field(ge=0, le=100_000_000)
    unit_cost_irr: Annotated[str, Field(max_length=80)] | StrictInt | None = None


class StocktakingInput(StrictInput):
    date: date
    period_id: str | None = Field(default=None, min_length=1, max_length=64)
    warehouse_id: str = Field(min_length=1, max_length=64)
    shortage_account_id: str | None = Field(default=None, max_length=36)
    surplus_account_id: str | None = Field(default=None, max_length=36)
    reference: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=500)
    items: list[StocktakingLineInput] = Field(min_length=1, max_length=100)


class StocktakingSheetItem(BaseModel):
    item_id: str
    item_code: str
    item_name: str
    base_unit: str
    system_quantity: int
    latest_movement_date: date | None


class StocktakingSheetResponse(BaseModel):
    warehouse_id: str
    warehouse_name: str
    as_of: date
    items: list[StocktakingSheetItem]


class StocktakingRow(BaseModel):
    id: str
    draft_id: str | None = None
    source_reference: str
    date: date
    warehouse_name: str
    counted_item_count: int
    variance_item_count: int
    shortage_count: int
    surplus_count: int
    reference: str
    description: str
    state: Literal["draft", "discarded", "posted", "reversed"]


class StocktakingList(BaseModel):
    items: list[StocktakingRow]
    next_cursor: str | None


class StocktakingOptions(BaseModel):
    can_create: bool
    warehouses: list[VoucherChoice]
