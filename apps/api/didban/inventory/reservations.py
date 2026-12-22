"""Reservation and sellable-stock service for approved sales orders."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.ledger import StockPosition, current_profile, lock_stock_items
from didban.ledger.journal_references import require_branch
from didban.persistence.inventory_ledger_models import InventoryReservation, InventoryStockBalance
from didban.trade import orders


@dataclass(frozen=True, slots=True)
class ReservationInput:
    order_id: uuid.UUID
    order_line_id: uuid.UUID
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    lot_id: uuid.UUID | None
    quantity: Decimal

    @property
    def position(self) -> StockPosition:
        return StockPosition(self.item_id, self.warehouse_id, self.branch_id, self.lot_id)


def _valid_quantity(quantity: Decimal, scale: int) -> Decimal:
    if not quantity.is_finite() or quantity <= 0:
        raise InvalidInputError("reservation quantity must be positive", field_name="quantity")
    normalized = quantity.quantize(Decimal(1).scaleb(-scale))
    if normalized != quantity:
        raise InvalidInputError(
            f"reservation quantity allows at most {scale} decimal places",
            field_name="quantity",
        )
    return normalized


def _lock_position(session: Session, company_id: uuid.UUID, value: ReservationInput) -> None:
    lock_stock_items(session, company_id, value.warehouse_id, (value.item_id,))


def _active_at(
    company_id: uuid.UUID, position: StockPosition
) -> tuple[ColumnElement[bool], ...]:
    return (
        InventoryReservation.company_id == company_id,
        InventoryReservation.item_id == position.item_id,
        InventoryReservation.warehouse_id == position.warehouse_id,
        InventoryReservation.branch_id.is_not_distinct_from(position.branch_id),
        InventoryReservation.lot_id.is_not_distinct_from(position.lot_id),
        InventoryReservation.status == "active",
    )


def _reserved_quantity(
    session: Session, company_id: uuid.UUID, position: StockPosition
) -> Decimal:
    query = select(
        func.sum(InventoryReservation.quantity - InventoryReservation.consumed_quantity)
    ).where(*_active_at(company_id, position))
    return Decimal(session.scalar(query) or 0)


def _balance(
    session: Session, company_id: uuid.UUID, position: StockPosition
) -> InventoryStockBalance | None:
    return session.scalar(
        select(InventoryStockBalance)
        .where(
            InventoryStockBalance.company_id == company_id,
            InventoryStockBalance.item_id == position.item_id,
            InventoryStockBalance.warehouse_id == position.warehouse_id,
            InventoryStockBalance.branch_id.is_not_distinct_from(position.branch_id),
            InventoryStockBalance.lot_id.is_not_distinct_from(position.lot_id),
            InventoryStockBalance.stock_state == "available",
            InventoryStockBalance.ownership == "owned",
        )
        .with_for_update()
    )


def create(
    session: Session, access: CompanyAccess, *, value: ReservationInput
) -> InventoryReservation:
    access = orders.lock_current_membership(session, access)
    access.require("stock_reservations", "create")
    require_branch(session, access, value.branch_id)
    order = orders.order_detail(session, access, kind="sale", order_id=value.order_id)
    line = next((line for line in order.lines if line.id == value.order_line_id), None)
    if line is None or line.item_id != value.item_id:
        raise InvalidInputError("select a line of this sales order", field_name="order_line_id")
    _lock_position(session, access.company_id, value)
    profile = current_profile(session, access.company_id, value.item_id)
    if profile.tracks_lots and value.lot_id is None:
        raise InvalidInputError("the item requires a lot", field_name="lot_id")
    quantity = _valid_quantity(value.quantity, profile.quantity_scale)
    if profile.tracks_serials and quantity != 1:
        raise InvalidInputError("reserve one unit per serial number", field_name="quantity")
    balance = _balance(session, access.company_id, value.position)
    on_hand = balance.quantity if balance is not None else Decimal(0)
    reserved = _reserved_quantity(session, access.company_id, value.position)
    if reserved + quantity > on_hand:
        raise InvalidInputError("reservation exceeds sellable stock", field_name="quantity")
    reservation = InventoryReservation(
        id=uuid.uuid4(),
        company_id=access.company_id,
        order_id=value.order_id,
        order_line_id=value.order_line_id,
        item_id=value.item_id,
        warehouse_id=value.warehouse_id,
        branch_id=value.branch_id,
        lot_id=value.lot_id,
        quantity=quantity,
        consumed_quantity=Decimal(0),
        status="active",
        version=1,
        created_by=access.actor.user_id,
        updated_at=datetime.now(UTC),
    )
    session.add(reservation)
    session.flush()
    return reservation


def get(
    session: Session, access: CompanyAccess, reservation_id: uuid.UUID
) -> InventoryReservation:
    access.require("stock_reservations", "view")
    reservation = session.scalar(
        select(InventoryReservation).where(
            InventoryReservation.company_id == access.company_id,
            InventoryReservation.id == reservation_id,
        )
    )
    if reservation is None:
        raise NotFoundError("reservation not found")
    require_branch(session, access, reservation.branch_id, allow_inactive=True)
    return reservation


def list_for_order(
    session: Session, access: CompanyAccess, order_id: uuid.UUID,
) -> list[InventoryReservation]:
    access.require("stock_reservations", "view")
    orders.get_order(session, access, kind="sale", order_id=order_id)
    query = select(InventoryReservation).where(
        InventoryReservation.company_id == access.company_id,
        InventoryReservation.order_id == order_id,
    )
    if access.branch_scope != "all":
        query = query.where(InventoryReservation.branch_id.in_(access.branch_ids))
    query = query.order_by(InventoryReservation.created_at, InventoryReservation.id)
    return list(session.scalars(query))


def release(
    session: Session,
    access: CompanyAccess,
    *,
    reservation_id: uuid.UUID,
    version: int,
) -> InventoryReservation:
    access = orders.lock_current_membership(session, access)
    access.require("stock_reservations", "edit")
    get(session, access, reservation_id)
    query = select(InventoryReservation).where(
        InventoryReservation.company_id == access.company_id,
        InventoryReservation.id == reservation_id,
    )
    position = session.execute(query.with_only_columns(
        InventoryReservation.warehouse_id, InventoryReservation.item_id,
    )).one_or_none()
    if position is None:
        raise NotFoundError("reservation not found")
    warehouse_id, item_id = position
    lock_stock_items(session, access.company_id, warehouse_id, (item_id,))
    reservation = session.scalars(query.with_for_update()).one()
    if reservation.version != version:
        raise ConflictError("reservation version changed", field_name="version")
    if reservation.status != "active":
        return reservation
    reservation.status = "released"
    reservation.version += 1
    reservation.updated_at = datetime.now(UTC)
    session.flush()
    return reservation


def check_dispatch_availability(
    session: Session,
    company_id: uuid.UUID,
    position: StockPosition,
    lines: Sequence[tuple[uuid.UUID, Decimal, str]],
) -> None:
    """Protect other order lines' reservations while the caller holds the stock lock."""
    reserved_by_line = dict(
        session.execute(
            select(
                InventoryReservation.order_line_id,
                func.sum(InventoryReservation.quantity - InventoryReservation.consumed_quantity),
            )
            .where(*_active_at(company_id, position))
            .group_by(InventoryReservation.order_line_id)
        ).tuples().all()
    )
    if not reserved_by_line:
        return
    balance = _balance(session, company_id, position)
    unreserved = (balance.quantity if balance is not None else Decimal(0)) - sum(
        reserved_by_line.values(), Decimal(0)
    )
    for order_line_id, quantity, field_name in lines:
        reserved = reserved_by_line.get(order_line_id, Decimal(0))
        covered = min(quantity, reserved)
        reserved_by_line[order_line_id] = reserved - covered
        unreserved -= quantity - covered
        if unreserved < 0:
            raise InvalidInputError(
                "dispatch exceeds stock available to this order line",
                field_name=field_name,
            )


def consume_for_order_line(
    session: Session,
    *,
    company_id: uuid.UUID,
    order_line_id: uuid.UUID,
    position: StockPosition,
    quantity: Decimal,
) -> tuple[InventoryReservation, ...]:
    """Consume active reservations for a posted dispatch line in the same transaction."""
    if quantity <= 0:
        return ()
    reservations = session.scalars(
        select(InventoryReservation)
        .where(
            *_active_at(company_id, position),
            InventoryReservation.order_line_id == order_line_id,
        )
        .order_by(InventoryReservation.created_at, InventoryReservation.id)
        .with_for_update()
    ).all()
    if not reservations:
        return ()
    remaining = quantity
    for reservation in reservations:
        available = reservation.quantity - reservation.consumed_quantity
        consumed = min(remaining, available)
        reservation.consumed_quantity += consumed
        reservation.version += 1
        reservation.updated_at = datetime.now(UTC)
        if reservation.consumed_quantity == reservation.quantity:
            reservation.status = "consumed"
        remaining -= consumed
        if remaining == 0:
            break
    session.flush()
    return tuple(reservations)


def sellable_quantity(
    session: Session, access: CompanyAccess, *, value: ReservationInput
) -> Decimal:
    access.require("stock_reservations", "view")
    require_branch(session, access, value.branch_id)
    return unreserved_quantity(session, access.company_id, value.position)


def unreserved_quantity(
    session: Session, company_id: uuid.UUID, position: StockPosition
) -> Decimal:
    balance = _balance(session, company_id, position)
    on_hand = balance.quantity if balance is not None else Decimal(0)
    return on_hand - _reserved_quantity(session, company_id, position)
