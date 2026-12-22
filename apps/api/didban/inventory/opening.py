"""Migrate owned opening stock against the exact approved opening journal."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import TypedDict, cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError
from didban.inventory import ledger
from didban.persistence.inventory_ledger_models import InventoryLot, InventoryMovement
from didban.persistence.models import ChartAccountRole

WORKFLOW = "opening_inventory"


class OpeningRow(TypedDict):
    row: int
    journal_position: int
    item_id: str
    warehouse_id: str
    lot_id: str | None
    quantity: str
    value_irr: str
    account_id: str


def rows(operation: dict | None) -> list[OpeningRow]:
    if operation is None or operation.get("workflow") != WORKFLOW:
        return []
    return cast(list[OpeningRow], operation["rows"])


def _position(value: OpeningRow, branch_id: uuid.UUID | None) -> ledger.StockPosition:
    return ledger.StockPosition(
        uuid.UUID(value["item_id"]),
        uuid.UUID(value["warehouse_id"]),
        branch_id,
        uuid.UUID(value["lot_id"]) if value["lot_id"] else None,
    )


def validate(
    session: Session,
    access: CompanyAccess,
    value: OpeningRow,
    *,
    branch_id: uuid.UUID | None,
    day: date,
) -> None:
    position = _position(value, branch_id)
    for kind, record_id in (("item", position.item_id), ("warehouse", position.warehouse_id)):
        master_data.require_reference(
            session,
            access,
            kind=kind,
            record_id=record_id,
            branch_id=branch_id,
            field_name=f"stock_{kind}_id",
        )
    if (
        position.lot_id is not None
        and session.scalar(
            select(InventoryLot.id).where(
                InventoryLot.company_id == access.company_id,
                InventoryLot.id == position.lot_id,
                InventoryLot.item_id == position.item_id,
            )
        )
        is None
    ):
        raise InvalidInputError("lot must belong to this item", field_name="stock_lot_id")
    role = session.get(ChartAccountRole, (access.company_id, "inventory"), populate_existing=True)
    if role is None or str(role.account_id) != value["account_id"]:
        raise InvalidInputError("select the inventory control account", field_name="account_code")
    ledger.validate_opening(
        session,
        access.company_id,
        position,
        day,
        Decimal(value["quantity"]),
    )


def _lock(
    session: Session,
    company_id: uuid.UUID,
    positions: Sequence[ledger.StockPosition],
) -> None:
    warehouses: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for position in positions:
        warehouses[position.warehouse_id].add(position.item_id)
    for warehouse_id, item_ids in sorted(warehouses.items()):
        ledger.lock_stock_items(session, company_id, warehouse_id, item_ids)


def lock_for_posting(
    session: Session,
    company_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    operation: dict | None,
    reversed_operation: dict | None,
) -> None:
    values = rows(operation) or rows(reversed_operation)
    if values:
        _lock(session, company_id, [_position(value, branch_id) for value in values])


def post(
    session: Session,
    access: CompanyAccess,
    *,
    values: list[OpeningRow],
    journal_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    day: date,
) -> None:
    access.require("opening_inventory", "approve")
    positions = [_position(value, branch_id) for value in values]
    _lock(session, access.company_id, positions)
    for value, position in zip(values, positions, strict=True):
        validate(session, access, value, branch_id=branch_id, day=day)
        ledger.post_inbound(
            session,
            company_id=access.company_id,
            kind="opening",
            position=position,
            source=ledger.StockSource(
                WORKFLOW,
                journal_id,
                uuid.uuid5(journal_id, str(value["row"])),
                day,
                journal_id,
                access.actor.user_id,
            ),
            quantity=Decimal(value["quantity"]),
            value_irr=Decimal(value["value_irr"]),
        )


def reverse(
    session: Session,
    access: CompanyAccess,
    *,
    original_id: uuid.UUID,
    journal_id: uuid.UUID,
    day: date,
) -> None:
    access.require("opening_inventory", "approve")
    movements = list(
        session.scalars(
            select(InventoryMovement)
            .where(
                InventoryMovement.company_id == access.company_id,
                InventoryMovement.journal_id == original_id,
                InventoryMovement.source_kind == WORKFLOW,
            )
            .order_by(InventoryMovement.posting_sequence)
        )
    )
    if not movements:
        raise ConflictError("the opening inventory movements are unavailable")
    positions = [
        ledger.StockPosition(move.item_id, move.warehouse_id, move.branch_id, move.lot_id)
        for move in movements
    ]
    _lock(session, access.company_id, positions)
    for move, position in zip(movements, positions, strict=True):
        ledger.reverse_opening(
            session,
            original=move,
            position=position,
            source=ledger.StockSource(
                "opening_inventory_reversal",
                journal_id,
                move.id,
                day,
                journal_id,
                access.actor.user_id,
            ),
        )


def apply_posting(
    session: Session,
    access: CompanyAccess,
    *,
    journal_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    day: date,
    operation: dict | None,
    correction: tuple[uuid.UUID, dict | None] | None,
) -> None:
    if values := rows(operation):
        post(
            session,
            access,
            values=values,
            journal_id=journal_id,
            branch_id=branch_id,
            day=day,
        )
    if correction is not None and rows(correction[1]):
        reverse(session, access, original_id=correction[0], journal_id=journal_id, day=day)
