"""Read-only inventory ledger and landed-cost reports."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Select,
    and_,
    case,
    func,
    literal,
    select,
    union_all,
)
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql.selectable import Subquery

from didban.access.service import CompanyAccess
from didban.errors import InvalidInputError, NotFoundError
from didban.inventory.ledger import StockState
from didban.ledger.journal_references import branch_visible
from didban.persistence.inventory_ledger_models import (
    InventoryCostLayer,
    InventoryLayerAdjustment,
    InventoryLot,
    InventoryMovement,
    InventoryReservation,
    InventoryStockBalance,
    PurchaseCostDocument,
    PurchaseCostLine,
)
from didban.persistence.master_data_models import MasterDataRecord


@dataclass(frozen=True, slots=True)
class StockFilters:
    item_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    stock_state: StockState | None = None


@dataclass(frozen=True, slots=True)
class CostImpact:
    cost_id: uuid.UUID
    reference: str
    cost_date: date
    basis: str
    amount_irr: Decimal
    allocated_irr: Decimal
    remaining_irr: Decimal
    consumed_irr: Decimal
    status: str
    lines: tuple[dict[str, object], ...]


@dataclass(frozen=True, slots=True)
class CardexRow:
    entry_id: uuid.UUID
    posting_sequence: int | None
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    lot_id: uuid.UUID | None
    stock_state: str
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


@dataclass(frozen=True, slots=True)
class StockBalanceRow:
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    lot_id: uuid.UUID | None
    stock_state: str
    ownership: str
    quantity: Decimal
    reserved_quantity: Decimal
    sellable_quantity: Decimal
    value_irr: Decimal


@dataclass(frozen=True, slots=True)
class StockWatchRow:
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    lot_id: uuid.UUID | None
    stock_state: str
    quantity: Decimal
    expires_on: date | None
    last_inbound_on: date | None
    last_sale_on: date | None
    sold_in_window: Decimal
    expiry_status: str
    idle: bool


StockWatchAlert = Literal["idle", "expired", "expiring", "unknown"]


def stock_watch(
    session: Session,
    access: CompanyAccess,
    *,
    filters: StockFilters,
    as_of: date,
    idle_days: int,
    expiry_days: int,
    limit: int | None,
    offset: int,
    alert: StockWatchAlert | None = None,
) -> tuple[StockWatchRow, ...]:
    """Evaluate historical physical balances and stock activity from posted movements."""
    access.require("inventory", "view")
    movement, lot = InventoryMovement, InventoryLot
    start = date.fromordinal(max(date.min.toordinal(), as_of.toordinal() - idle_days + 1))
    expiry_end = date.fromordinal(min(date.max.toordinal(), as_of.toordinal() + expiry_days))
    position = (
        movement.item_id,
        movement.warehouse_id,
        movement.branch_id,
        movement.lot_id,
        movement.stock_state,
    )
    issued = movement.movement_kind == "sales_issue"
    inbound = movement.direction == "in"
    quantity = func.sum(case((inbound, movement.quantity), else_=-movement.quantity))
    rows = (
        select(
            *position,
            quantity.label("quantity"),
            func.max(movement.document_date).filter(inbound).label("last_inbound_on"),
            func.max(movement.document_date).filter(issued).label("last_sale_on"),
            func.coalesce(
                func.sum(movement.quantity).filter(
                    issued,
                    movement.document_date >= start,
                ),
                0,
            ).label("sold_in_window"),
        )
        .where(
            *_stock_scope(movement, access, filters),
            movement.ownership == "owned",
            movement.stock_state != "in_transit",
            movement.document_date <= as_of,
        )
        .group_by(*position)
        .having(quantity > 0)
        .subquery()
    )
    stock = rows.c
    expiry_status = case(
        (lot.expires_on < as_of, "expired"),
        (lot.expires_on <= expiry_end, "expiring"),
        (lot.expires_on.is_not(None), "dated"),
        else_="unknown",
    )
    idle = func.greatest(stock.last_inbound_on, stock.last_sale_on) < start
    query = (
        select(
            rows,
            lot.expires_on,
            expiry_status.label("expiry_status"),
            idle.label("idle"),
        )
        .outerjoin(
            lot,
            and_(lot.company_id == access.company_id, lot.id == stock.lot_id),
        )
        .order_by(
            lot.expires_on.nulls_last(),
            stock.item_id,
            stock.warehouse_id,
            stock.branch_id,
            stock.lot_id,
            stock.stock_state,
        )
        .limit(limit)
        .offset(offset)
    )
    if alert is not None:
        query = query.where(idle if alert == "idle" else expiry_status == alert)
    return tuple(StockWatchRow(**row) for row in session.execute(query).mappings())


def cost_impact(session: Session, access: CompanyAccess, cost_id: uuid.UUID) -> CostImpact:
    access.require("inventory", "view")
    cost = session.scalar(
        select(PurchaseCostDocument).where(
            PurchaseCostDocument.company_id == access.company_id,
            PurchaseCostDocument.id == cost_id,
        )
    )
    if cost is None or not branch_visible(access, cost.branch_id):
        raise NotFoundError("purchase cost document not found")
    rows = session.execute(
        select(PurchaseCostLine, InventoryCostLayer.branch_id)
        .join(
            InventoryLayerAdjustment,
            and_(
                InventoryLayerAdjustment.company_id == PurchaseCostLine.company_id,
                InventoryLayerAdjustment.layer_id == PurchaseCostLine.layer_id,
                InventoryLayerAdjustment.source_document_id == cost_id,
            ),
        )
        .join(
            InventoryCostLayer,
            and_(
                InventoryCostLayer.company_id == PurchaseCostLine.company_id,
                InventoryCostLayer.id == PurchaseCostLine.layer_id,
            ),
        )
        .where(
            PurchaseCostLine.company_id == access.company_id,
            PurchaseCostLine.cost_id == cost_id,
        )
        .order_by(PurchaseCostLine.position)
    ).all()
    if any(not branch_visible(access, branch_id) for _, branch_id in rows):
        raise NotFoundError("purchase cost document not found")
    lines = tuple(
        {
            "receipt_line_id": line.receipt_line_id,
            "layer_id": line.layer_id,
            "basis_amount": line.basis_amount,
            "allocated_irr": line.allocated_irr,
            "remaining_share_irr": line.remaining_share_irr,
            "consumed_share_irr": line.consumed_share_irr,
        }
        for line, _ in rows
    )
    allocated = sum((line["allocated_irr"] for line in lines), Decimal(0))
    remaining = sum((line["remaining_share_irr"] for line in lines), Decimal(0))
    consumed = sum((line["consumed_share_irr"] for line in lines), Decimal(0))
    return CostImpact(
        cost.id,
        cost.reference,
        cost.cost_date,
        cost.basis,
        cost.amount_irr,
        allocated,
        remaining,
        consumed,
        "posted" if rows else "draft",
        lines,
    )


def _stock_scope(
    model: type[InventoryMovement] | type[InventoryStockBalance],
    access: CompanyAccess,
    filters: StockFilters,
) -> tuple[ColumnElement[bool], ...]:
    conditions = [model.company_id == access.company_id]
    if access.branch_scope != "all":
        conditions.append(model.branch_id.in_(access.branch_ids))
    for column, value in (
        (model.item_id, filters.item_id),
        (model.warehouse_id, filters.warehouse_id),
        (model.branch_id, filters.branch_id),
        (model.lot_id, filters.lot_id),
        (model.stock_state, filters.stock_state),
    ):
        if value is not None:
            conditions.append(column == value)
    return tuple(conditions)


def owned_stock_events(
    access: CompanyAccess, filters: StockFilters, through_date: date | None
) -> Subquery:
    """Dated movements and the remaining stock share of cost adjustments."""
    movement = InventoryMovement
    movement_scope = (
        *_stock_scope(movement, access, filters),
        movement.ownership == "owned",
    )
    position = (
        movement.item_id,
        movement.warehouse_id,
        movement.branch_id,
        movement.lot_id,
        movement.stock_state,
    )
    movements = select(
        movement.id.label("entry_id"),
        movement.posting_sequence,
        *position,
        movement.document_date,
        movement.movement_kind,
        movement.direction,
        movement.source_kind,
        movement.source_document_id,
        movement.source_line_id,
        movement.journal_id,
        movement.quantity,
        movement.value_irr,
        movement.posted_at,
    ).where(*movement_scope)

    adjustment, layer = InventoryLayerAdjustment, InventoryCostLayer
    adjustments = (
        select(
            adjustment.id.label("entry_id"),
            literal(None, BigInteger).label("posting_sequence"),
            *position,
            adjustment.document_date,
            adjustment.adjustment_kind.label("movement_kind"),
            literal("adjustment").label("direction"),
            adjustment.source_kind,
            adjustment.source_document_id,
            movement.source_line_id,
            adjustment.journal_id,
            literal(Decimal(0)).label("quantity"),
            adjustment.remaining_share_irr.label("value_irr"),
            adjustment.posted_at,
        )
        .join_from(
            adjustment,
            layer,
            and_(layer.company_id == adjustment.company_id, layer.id == adjustment.layer_id),
        )
        .join_from(
            layer,
            movement,
            and_(movement.company_id == layer.company_id, movement.id == layer.movement_id),
        )
        .where(*movement_scope, adjustment.remaining_share_irr != 0)
    )
    if through_date is not None:
        movements = movements.where(movement.document_date <= through_date)
        adjustments = adjustments.where(adjustment.document_date <= through_date)
    return union_all(movements, adjustments).subquery()


def stock_cardex(
    session: Session,
    access: CompanyAccess,
    *,
    filters: StockFilters,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[CardexRow, ...]:
    access.require("inventory", "view")
    if start_date is not None and end_date is not None and end_date < start_date:
        raise InvalidInputError("provide an inclusive date range", field_name="start_date")

    events = owned_stock_events(access, filters, end_date)
    event = events.c
    order = (event.document_date, event.posted_at, event.posting_sequence, event.entry_id)
    signed_quantity = case((event.direction == "out", -event.quantity), else_=event.quantity)
    signed_value = case((event.direction == "out", -event.value_irr), else_=event.value_irr)
    # Carry balances forward before applying the first displayed date.
    running = select(
        events,
        func.sum(signed_quantity)
        .over(partition_by=event.item_id, order_by=order, rows=(None, 0))
        .label("quantity_balance"),
        func.sum(signed_value)
        .over(partition_by=event.item_id, order_by=order, rows=(None, 0))
        .label("value_balance_irr"),
    ).subquery()
    row = running.c
    query = select(*(column for column in row if column.key != "posted_at"))
    if start_date is not None:
        query = query.where(row.document_date >= start_date)
    query = query.order_by(row.document_date, row.posted_at, row.posting_sequence, row.entry_id)
    return tuple(CardexRow(**result) for result in session.execute(query).mappings())


InventoryDocumentType = Literal[
    "purchase_receipt",
    "purchase_return",
    "sales_return",
    "sales_issue",
    "branch_receipt",
    "branch_dispatch",
    "branch_loss",
    "transfer_receipt",
    "transfer_dispatch",
    "location_receipt",
    "location_dispatch",
    "consignment_receipt",
    "consignment_return",
    "promotion",
    "stocktake_surplus",
    "stocktake_shortage",
    "quarantine",
    "release",
    "purchase_arrival",
    "opening",
    "other",
]


def stock_documents(
    session: Session,
    access: CompanyAccess,
    *,
    direction: Literal["in", "out"],
    document_type: InventoryDocumentType | None,
    filters: StockFilters,
    limit: int,
    offset: int,
) -> list[tuple[InventoryMovement, InventoryDocumentType]]:
    """List physical warehouse document lines, excluding paired transit/state bookkeeping."""
    access.require("inventory", "view")
    move = InventoryMovement
    dispatch, arrival = aliased(move), aliased(move)
    source, destination = aliased(MasterDataRecord), aliased(MasterDataRecord)
    location_transfer = (
        select(dispatch.id)
        .join(
            arrival,
            and_(
                arrival.company_id == dispatch.company_id,
                arrival.counterpart_movement_id == dispatch.id,
            ),
        )
        .join(
            source,
            and_(source.company_id == dispatch.company_id, source.id == dispatch.warehouse_id),
        )
        .join(
            destination,
            and_(
                destination.company_id == arrival.company_id, destination.id == arrival.warehouse_id
            ),
        )
        .where(
            dispatch.company_id == move.company_id,
            dispatch.source_document_id == move.source_document_id,
            dispatch.item_id == move.item_id,
            dispatch.lot_id.is_not_distinct_from(move.lot_id),
            case(
                (move.direction == "out", dispatch.id == move.id),
                else_=arrival.warehouse_id == move.warehouse_id,
            ),
            dispatch.source_kind == "inventory_transfer",
            dispatch.direction == "out",
            func.coalesce(source.parent_warehouse_id, source.id)
            == func.coalesce(destination.parent_warehouse_id, destination.id),
        )
        .correlate(move)
        .exists()
    )
    kind = case(
        (move.source_kind == "branch_transfer_receipt", "branch_receipt"),
        (move.source_kind == "branch_transfer_dispatch", "branch_dispatch"),
        (move.source_kind == "branch_transfer_loss", "branch_loss"),
        (
            move.source_kind == "inventory_transfer:complete",
            case((location_transfer, "location_receipt"), else_="transfer_receipt"),
        ),
        (
            move.source_kind == "inventory_transfer",
            case((location_transfer, "location_dispatch"), else_="transfer_dispatch"),
        ),
        (move.source_kind == "purchase_transit_arrival", "purchase_arrival"),
        (
            move.source_kind == "consignment",
            case((move.direction == "in", "consignment_receipt"), else_="consignment_return"),
        ),
        (move.source_kind == "promotional_issue", "promotion"),
        (move.source_kind == "stocktake_surplus", "stocktake_surplus"),
        (move.source_kind == "stocktake_shortage", "stocktake_shortage"),
        (
            move.movement_kind.in_(
                (
                    "purchase_receipt",
                    "purchase_return",
                    "sales_return",
                    "sales_issue",
                    "opening",
                    "quarantine",
                    "release",
                )
            ),
            move.movement_kind,
        ),
        else_="other",
    ).label("document_type")
    query = select(move, kind).where(
        *_stock_scope(move, access, filters),
        move.direction == direction,
        # A dispatch enters transit; receipt leaves it. Only the physical side
        # of these transactions belongs to the receipt/issue lists.
        (move.stock_state != "in_transit") | (move.source_kind == "branch_transfer_loss"),
        ~and_(move.direction == "in", move.movement_kind == "quarantine"),
        ~and_(move.direction == "out", move.movement_kind == "release"),
    )
    if document_type is not None:
        query = query.where(kind == document_type)
    query = (
        query.order_by(move.document_date.desc(), move.posting_sequence.desc(), move.id)
        .limit(limit)
        .offset(offset)
    )
    return list(session.execute(query).all())


def stock_balances(
    session: Session,
    access: CompanyAccess,
    *,
    filters: StockFilters,
    limit: int | None,
    offset: int,
) -> tuple[StockBalanceRow, ...]:
    access.require("inventory", "view")
    balance = InventoryStockBalance
    query = (
        stock_balance_query(access, filters)
        .order_by(
            balance.item_id,
            balance.warehouse_id,
            balance.branch_id,
            balance.lot_id,
            balance.stock_state,
            balance.ownership,
            balance.id,
        )
        .limit(limit)
        .offset(offset)
    )
    return tuple(StockBalanceRow(**row) for row in session.execute(query).mappings())


def stock_balance_query(access: CompanyAccess, filters: StockFilters) -> Select:
    """Current scoped balances with reservations at the exact branch and lot."""
    balance, reservation = InventoryStockBalance, InventoryReservation
    reserved = (
        select(func.coalesce(func.sum(reservation.quantity - reservation.consumed_quantity), 0))
        .where(
            reservation.company_id == balance.company_id,
            reservation.item_id == balance.item_id,
            reservation.warehouse_id == balance.warehouse_id,
            reservation.branch_id.is_not_distinct_from(balance.branch_id),
            reservation.lot_id.is_not_distinct_from(balance.lot_id),
            reservation.status == "active",
        )
        .correlate(balance)
        .scalar_subquery()
    )
    sellable_position = and_(balance.stock_state == "available", balance.ownership == "owned")
    reserved_quantity = case((sellable_position, reserved), else_=0).label("reserved_quantity")
    return select(
        balance.item_id,
        balance.warehouse_id,
        balance.branch_id,
        balance.lot_id,
        balance.stock_state,
        balance.ownership,
        balance.quantity,
        reserved_quantity,
        case((sellable_position, balance.quantity - reserved), else_=0).label("sellable_quantity"),
        balance.value_irr,
    ).where(*_stock_scope(balance, access, filters))


def warehouse_totals(
    session: Session, access: CompanyAccess, *, filters: StockFilters,
    limit: int | None, offset: int,
) -> tuple[StockBalanceRow, ...]:
    """Sum the root warehouse and its physical locations without counting any position twice."""
    access.require("inventory", "view")
    balance = stock_balance_query(access, replace(filters, warehouse_id=None)).subquery()
    warehouse = MasterDataRecord
    parent = func.coalesce(warehouse.parent_warehouse_id, warehouse.id).label("warehouse_id")
    dimensions = (
        balance.c.item_id, parent, balance.c.branch_id, balance.c.lot_id,
        balance.c.stock_state, balance.c.ownership,
    )
    query = select(
        *dimensions,
        func.sum(balance.c.quantity).label("quantity"),
        func.sum(balance.c.reserved_quantity).label("reserved_quantity"),
        func.sum(balance.c.sellable_quantity).label("sellable_quantity"),
        func.sum(balance.c.value_irr).label("value_irr"),
    ).join_from(balance, warehouse, and_(
        warehouse.company_id == access.company_id, warehouse.id == balance.c.warehouse_id,
        warehouse.kind == "warehouse",
    ))
    if filters.warehouse_id is not None:
        query = query.where(parent == filters.warehouse_id)
    query = query.group_by(*dimensions).order_by(*dimensions).limit(limit).offset(offset)
    return tuple(StockBalanceRow(**row) for row in session.execute(query).mappings())
