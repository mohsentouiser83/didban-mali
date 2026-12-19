"""Application operations for warehouse transfers and stock state changes."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError
from didban.inventory.ledger import (
    PostedMovement,
    StockPosition,
    StockSource,
    change_state,
    complete_transfer,
    transfer,
)
from didban.ledger import periods
from didban.ledger.journal_references import branch_visible
from didban.persistence.inventory_ledger_models import InventoryMovement
from didban.persistence.models import FiscalPeriod
from didban.trade.documents import get_active_warehouse
from didban.trade.orders import lock_current_membership


@dataclass(frozen=True, slots=True)
class MovementPair:
    outbound: PostedMovement
    inbound: PostedMovement


def _source(
    *,
    kind: str,
    document_id: uuid.UUID,
    line_id: uuid.UUID,
    document_date: date,
    journal_id: uuid.UUID | None,
    access: CompanyAccess,
) -> StockSource:
    return StockSource(
        kind=kind,
        document_id=document_id,
        line_id=line_id,
        document_date=document_date,
        journal_id=journal_id,
        posted_by=access.actor.user_id,
    )


def _existing_pair(
    session: Session,
    company_id: uuid.UUID,
    *,
    source_kinds: tuple[str, str],
    document: StockSource,
    source: StockPosition,
    destination: StockPosition,
    quantity: Decimal,
) -> MovementPair | None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:source, 0))"),
        {"source": f"didban.inventory.move:{company_id}:{source_kinds[0]}:{document.line_id}"},
    )
    rows = session.scalars(
        select(InventoryMovement).where(
            InventoryMovement.company_id == company_id,
            InventoryMovement.source_line_id == document.line_id,
            InventoryMovement.source_kind.in_(source_kinds),
        )
    ).all()
    if not rows:
        return None
    outbound = next((row for row in rows if row.direction == "out"), None)
    inbound = next((row for row in rows if row.direction == "in"), None)
    if outbound is None or inbound is None:
        raise ConflictError("the inventory operation is only partially posted")
    if inbound.counterpart_movement_id != outbound.id:
        raise ConflictError("the inventory operation has inconsistent movement references")
    for move, position in ((outbound, source), (inbound, destination)):
        recorded = StockPosition(
            move.item_id, move.warehouse_id, move.branch_id, move.lot_id, move.stock_state
        )
        if (
            recorded != position or move.quantity != quantity
            or move.source_document_id != document.document_id
            or move.document_date != document.document_date
            or move.journal_id != document.journal_id
        ):
            raise ConflictError("the inventory operation reference is already in use")
    return MovementPair(
        PostedMovement(
            outbound.id, outbound.posting_sequence, outbound.quantity, outbound.value_irr
        ),
        PostedMovement(inbound.id, inbound.posting_sequence, inbound.quantity, inbound.value_irr),
    )


def _require_branch(access: CompanyAccess, branch_id: uuid.UUID | None) -> None:
    if not branch_visible(access, branch_id):
        raise ConflictError(
            "the selected branch is outside your access scope", field_name="branch_id"
        )


def _check_warehouses(
    session: Session, access: CompanyAccess, source: StockPosition, destination: StockPosition
) -> None:
    for warehouse_id in sorted({source.warehouse_id, destination.warehouse_id}):
        warehouse = get_active_warehouse(session, access, warehouse_id)
        if warehouse.branch_id is not None and warehouse.branch_id != source.branch_id:
            raise InvalidInputError("select the warehouse branch", field_name="branch_id")


def _require_open_date(session: Session, access: CompanyAccess, document_date: date) -> None:
    year = session.scalar(select(FiscalPeriod.fiscal_year).where(
        FiscalPeriod.company_id == access.company_id,
        FiscalPeriod.start_date <= document_date,
        FiscalPeriod.end_date >= document_date,
    ))
    if year is None:
        raise InvalidInputError("select a date in a fiscal period", field_name="document_date")
    periods.require_open_for_commit(session, access, year=year, document_date=document_date)


def create_transfer(
    session: Session,
    access: CompanyAccess,
    *,
    document_id: uuid.UUID,
    line_id: uuid.UUID,
    document_date: date,
    journal_id: uuid.UUID | None,
    item_id: uuid.UUID,
    source_warehouse_id: uuid.UUID,
    destination_warehouse_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    lot_id: uuid.UUID | None,
    quantity: Decimal,
) -> MovementPair:
    access = lock_current_membership(session, access)
    access.require("inventory", "create")
    _require_branch(access, branch_id)
    source = StockPosition(item_id, source_warehouse_id, branch_id, lot_id)
    destination = StockPosition(item_id, destination_warehouse_id, branch_id, lot_id)
    transit = StockPosition(item_id, destination_warehouse_id, branch_id, lot_id, "in_transit")
    document = _source(
        kind="inventory_transfer", document_id=document_id, line_id=line_id,
        document_date=document_date, journal_id=journal_id, access=access,
    )
    existing = _existing_pair(
        session,
        access.company_id,
        source_kinds=("inventory_transfer", "inventory_transfer"),
        document=document,
        source=source,
        destination=transit,
        quantity=quantity,
    )
    if existing is not None:
        return existing
    _check_warehouses(session, access, source, destination)
    _require_open_date(session, access, document_date)
    outbound, inbound = transfer(
        session,
        company_id=access.company_id,
        source=source,
        destination=destination,
        document=document,
        quantity=quantity,
    )
    return MovementPair(outbound, inbound)


def receive_transfer(
    session: Session,
    access: CompanyAccess,
    *,
    document_id: uuid.UUID,
    line_id: uuid.UUID,
    document_date: date,
    journal_id: uuid.UUID | None,
    item_id: uuid.UUID,
    transit_warehouse_id: uuid.UUID,
    destination_warehouse_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    lot_id: uuid.UUID | None,
    quantity: Decimal,
) -> MovementPair:
    access = lock_current_membership(session, access)
    access.require("inventory", "create")
    _require_branch(access, branch_id)
    transit = StockPosition(item_id, transit_warehouse_id, branch_id, lot_id, "in_transit")
    destination = StockPosition(item_id, destination_warehouse_id, branch_id, lot_id)
    document = _source(
        kind="inventory_transfer", document_id=document_id, line_id=line_id,
        document_date=document_date, journal_id=journal_id, access=access,
    )
    existing = _existing_pair(
        session,
        access.company_id,
        source_kinds=("inventory_transfer:complete", "inventory_transfer:complete"),
        document=document,
        source=transit,
        destination=destination,
        quantity=quantity,
    )
    if existing is not None:
        return existing
    _check_warehouses(session, access, transit, destination)
    _require_open_date(session, access, document_date)
    outbound, inbound = complete_transfer(
        session,
        company_id=access.company_id,
        transit=transit,
        destination=destination,
        document=document,
        quantity=quantity,
    )
    return MovementPair(outbound, inbound)


def change_stock_state(
    session: Session,
    access: CompanyAccess,
    *,
    document_id: uuid.UUID,
    line_id: uuid.UUID,
    document_date: date,
    item_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    lot_id: uuid.UUID | None,
    from_state: Literal["available", "quarantined"],
    to_state: Literal["available", "quarantined"],
    quantity: Decimal,
) -> MovementPair:
    access = lock_current_membership(session, access)
    access.require("inventory", "edit")
    _require_branch(access, branch_id)
    if from_state == to_state:
        raise InvalidInputError("stock states must be different", field_name="to_state")
    operation_kind = "inventory_quarantine" if to_state == "quarantined" else "inventory_release"
    source = StockPosition(item_id, warehouse_id, branch_id, lot_id, from_state)
    destination = StockPosition(item_id, warehouse_id, branch_id, lot_id, to_state)
    document = _source(
        kind=operation_kind, document_id=document_id, line_id=line_id,
        document_date=document_date, journal_id=None, access=access,
    )
    existing = _existing_pair(
        session,
        access.company_id,
        source_kinds=(f"{operation_kind}:out", f"{operation_kind}:in"),
        document=document,
        source=source,
        destination=destination,
        quantity=quantity,
    )
    if existing is not None:
        return existing
    _check_warehouses(session, access, source, destination)
    _require_open_date(session, access, document_date)
    outbound, inbound = change_state(
        session,
        company_id=access.company_id,
        item_id=item_id,
        warehouse_id=warehouse_id,
        branch_id=branch_id,
        lot_id=lot_id,
        from_state=from_state,
        to_state=to_state,
        source=document,
        quantity=quantity,
    )
    return MovementPair(outbound, inbound)
