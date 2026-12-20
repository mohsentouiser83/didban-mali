"""Deterministic invoice workbook previews, with row and column evidence."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from didban.assistant import service
from didban.errors import InvalidInputError
from didban.trade import orders
from didban.workbooks import workbook

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
POLICY = "invoice_workbook_v1"
_FIELDS = (
    workbook.Field("order_id", "شناسهٔ سفارش", aliases=("کد سفارش",)),
    workbook.Field("warehouse_id", "شناسهٔ انبار", aliases=("کد انبار",)),
    workbook.Field("document_date", "تاریخ صورت‌حساب", cell_type="date"),
    workbook.Field("order_line_id", "شناسهٔ ردیف سفارش"),
    workbook.Field("quantity", "مقدار", cell_type="amount"),
    workbook.Field("unit_price_irr", "قیمت واحد ریال", cell_type="amount"),
    workbook.Field("movement_line_id", "شناسهٔ ردیف گردش انبار", required=False),
    workbook.Field("matched_quantity", "مقدار تطبیق", required=False, cell_type="amount"),
)


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: str = Field(min_length=1, max_length=31)
    header_row: int = Field(default=1, ge=1, le=workbook.MAX_HEADER_ROWS)
    columns: dict[str, Annotated[int, Field(ge=1, le=workbook.MAX_COLUMNS)]] = Field(
        min_length=1, max_length=len(_FIELDS)
    )

    def workbook_mapping(self) -> workbook.Mapping:
        return workbook.Mapping(self.sheet, self.columns, self.header_row)


def template() -> bytes:
    return workbook.template(_FIELDS)


def _invoice(kind: orders.OrderKind, rows: list[workbook.Row]) -> service.Invoice:
    anchors = {
        tuple(row.values.get(field) for field in ("order_id", "warehouse_id", "document_date"))
        for row in rows
    }
    if len(anchors) != 1:
        raise InvalidInputError("review a single order, warehouse and invoice date per workbook")
    order_id, warehouse_id, document_date = anchors.pop()
    lines = []
    for row in rows:
        values = row.values
        movement = values.get("movement_line_id")
        matched = values.get("matched_quantity")
        if (movement is None) != (matched is None):
            raise InvalidInputError(
                "provide both matching columns on the same row", field_name=f"rows.{row.row}"
            )
        lines.append(
            {
                "order_line_id": values["order_line_id"],
                "quantity": values["quantity"],
                "unit_price_irr": values["unit_price_irr"],
                "matches": [{"document_line_id": movement, "quantity": matched}]
                if movement is not None
                else [],
            }
        )
    try:
        return service.Invoice.model_validate(
            {
                "operation": "draft_invoice",
                "kind": kind,
                "order_id": uuid.UUID(order_id or ""),
                "warehouse_id": uuid.UUID(warehouse_id or ""),
                "document_date": document_date,
                "lines": lines,
            }
        )
    except (ValidationError, ValueError) as exc:
        raise InvalidInputError(
            "review invalid invoice dates, identifiers or line amounts"
        ) from exc


def preview(
    kind: orders.OrderKind,
    content: bytes,
    mapping: Mapping | None = None,
) -> dict[str, Any]:
    with workbook.open_workbook(content) as book:
        sheets = workbook.describe(book)
        configured = mapping.workbook_mapping() if mapping else workbook.propose(sheets, _FIELDS)
        if configured is None:
            return {
                "policy_version": POLICY,
                "status": "mapping_required",
                "sheets": [asdict(sheet) for sheet in sheets],
            }
        workbook.validate_mapping(configured, _FIELDS, sheets)
        rows = workbook.read_rows(book, _FIELDS, configured)
    result: dict[str, Any] = {
        "policy_version": POLICY,
        "status": "review",
        "mapping": asdict(configured),
        "rows": [asdict(row) for row in rows],
        "proposed_invoice": None,
    }
    if not rows or len(rows) > orders.MAX_LINES or any(row.errors for row in rows):
        result["status"] = "rows_require_review"
        return result
    try:
        invoice = _invoice(kind, rows)
    except InvalidInputError as exc:
        result.update(status="rows_require_review", reason=str(exc), field=exc.field_name)
    else:
        result["proposed_invoice"] = invoice.model_dump(mode="json")
    return result
