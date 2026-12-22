"""Receive and return identified merchandise held for another party."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory import ledger
from didban.ledger import periods
from didban.ledger.journal_inputs import required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.inventory_ledger_models import InventoryLot, InventoryMovement
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import FiscalPeriod
from didban.persistence.stage2_models import InventoryConsignment
from didban.trade import documents, orders

Direction = Literal["in", "out"]
SOURCE = "consignment"


def _consignment(
    session: Session,
    access: CompanyAccess,
    consignment_id: uuid.UUID,
    *,
    lock: bool = False,
) -> tuple[InventoryConsignment, uuid.UUID | None]:
    query = select(InventoryConsignment).where(
        InventoryConsignment.company_id == access.company_id,
        InventoryConsignment.id == consignment_id,
    )
    if lock:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"didban.inventory.consignment:{access.company_id}:{consignment_id}"},
        )
    item = session.scalar(query)
    if item is None:
        raise NotFoundError("consignment not found")
    if lock:
        warehouse = documents.get_active_warehouse(session, access, item.warehouse_id)
    else:
        warehouse = session.scalar(
            select(MasterDataRecord).where(
                MasterDataRecord.company_id == access.company_id,
                MasterDataRecord.id == item.warehouse_id,
                MasterDataRecord.kind == "warehouse",
            )
        )
        if warehouse is None:
            raise NotFoundError("consignment warehouse not found")
    require_branch(session, access, warehouse.branch_id, allow_inactive=not lock)
    return item, warehouse.branch_id


def _movements(session: Session, access: CompanyAccess, item: InventoryConsignment):
    row = InventoryMovement
    return (
        select(row)
        .where(
            row.company_id == access.company_id,
            row.source_kind == SOURCE,
            row.source_document_id == item.id,
        )
        .order_by(row.posting_sequence)
    )


def list_consignments(
    session: Session, access: CompanyAccess, limit: int, offset: int,
) -> list[InventoryConsignment]:
    access.require("consignments", "view")
    query = select(InventoryConsignment).join(
        MasterDataRecord, MasterDataRecord.id == InventoryConsignment.warehouse_id,
    ).where(InventoryConsignment.company_id == access.company_id,
            MasterDataRecord.company_id == access.company_id)
    if access.branch_scope != "all":
        query = query.where(MasterDataRecord.branch_id.in_(access.branch_ids))
    return list(session.scalars(query.order_by(
        InventoryConsignment.created_at.desc(), InventoryConsignment.id,
    ).limit(limit).offset(offset)))


def history(
    session: Session,
    access: CompanyAccess,
    consignment_id: uuid.UUID,
) -> list[InventoryMovement]:
    access.require("consignments", "view")
    item, branch_id = _consignment(session, access, consignment_id)
    query = _movements(session, access, item)
    if access.branch_scope != "all":
        query = query.where(InventoryMovement.branch_id.is_not_distinct_from(branch_id))
    return list(session.scalars(query))


def post(
    session: Session,
    access: CompanyAccess,
    consignment_id: uuid.UUID,
    *,
    request_key: str,
    direction: Direction,
    quantity: Decimal,
    document_date: date,
    lot_id: uuid.UUID | None,
) -> InventoryMovement:
    access = orders.lock_current_membership(session, access)
    access.require("consignments", "approve")
    item, branch_id = _consignment(session, access, consignment_id, lock=True)
    source_id = uuid.uuid5(item.id, required_text(request_key, "idempotency_key", maximum=120))
    movements = list(session.scalars(_movements(session, access, item)))
    if any(move.branch_id != branch_id for move in movements):
        raise ConflictError("the consignment movement belongs to a different warehouse branch")
    existing = next((move for move in movements if move.source_line_id == source_id), None)
    if existing is not None:
        if (existing.direction, existing.quantity, existing.document_date, existing.lot_id) != (
            direction,
            quantity,
            document_date,
            lot_id,
        ):
            raise ConflictError(
                "consignment request identity is in use", field_name="idempotency_key"
            )
        return existing
    if item.status != "active":
        raise ConflictError("consignment is no longer active")
    if not quantity.is_finite() or not 0 < quantity < Decimal("1e18"):
        raise InvalidInputError("enter a positive consignment quantity", field_name="quantity")
    if movements and document_date < movements[-1].document_date:
        raise ConflictError("movement date precedes the consignment's latest movement")
    if (
        lot_id is not None
        and session.scalar(
            select(InventoryLot.id).where(
                InventoryLot.company_id == access.company_id,
                InventoryLot.id == lot_id,
                InventoryLot.item_id == item.item_id,
            )
        )
        is None
    ):
        raise InvalidInputError("select a lot of this item", field_name="lot_id")
    received = sum(move.quantity for move in movements if move.direction == "in")
    held = sum(
        move.quantity if move.direction == "in" else -move.quantity
        for move in movements
        if move.lot_id == lot_id
    )
    capacity = item.quantity - received if direction == "in" else held
    if quantity > capacity:
        raise InvalidInputError("quantity exceeds the consignment balance", field_name="quantity")
    master_data.require_reference(
        session,
        access,
        record_id=item.owner_id,
        kind="counterparty",
        branch_id=branch_id,
        field_name="owner_id",
    )
    ledger.lock_stock_items(session, access.company_id, item.warehouse_id, (item.item_id,))
    year = session.scalar(
        select(FiscalPeriod.fiscal_year).where(
            FiscalPeriod.company_id == access.company_id,
            FiscalPeriod.start_date <= document_date,
            FiscalPeriod.end_date >= document_date,
        )
    )
    if year is None:
        raise InvalidInputError("select a date in a fiscal period", field_name="document_date")
    periods.require_open_for_commit(session, access, year=year, document_date=document_date)
    result = ledger.post_consigned(
        session,
        company_id=access.company_id,
        owner_id=item.owner_id,
        direction=direction,
        position=ledger.StockPosition(item.item_id, item.warehouse_id, branch_id, lot_id),
        source=ledger.StockSource(
            SOURCE, item.id, source_id, document_date, None, access.actor.user_id
        ),
        quantity=quantity,
    )
    numbering.issue_document_number(
        session, access, "consignment_receipt" if direction == "in" else "consignment_dispatch",
        result.id, document_date,
    )
    record_audit(
        session,
        access,
        event="inventory.consignment_moved",
        detail={
            "id": str(item.id),
            "movement_id": str(result.id),
            "direction": direction,
        },
    )
    return result
