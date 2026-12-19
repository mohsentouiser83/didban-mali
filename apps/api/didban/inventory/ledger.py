"""Post owned stock movements to the shared inventory ledger.

Every movement takes the next company posting sequence, inbound movements open a
FIFO cost layer, outbound movements consume eligible layers with the D33 rounding,
and the stock balance of the position changes in the same transaction.

Lock order: stock positions (``lock_stock_items``), then the company posting counter.
A caller posting several lines must lock every affected item before the first post.
"""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Final, Literal

from sqlalchemy import ColumnElement, and_, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from didban.errors import ConflictError, InvalidInputError
from didban.inventory.costing import PURCHASE_COST_SOURCES
from didban.inventory.fifo import FifoLayer, InsufficientStockError, allocate_fifo
from didban.persistence.inventory_ledger_models import (
    InventoryCarriedLandedCost,
    InventoryCostLayer,
    InventoryItemProfile,
    InventoryLandedCostConsumption,
    InventoryLayerAdjustment,
    InventoryLayerConsumption,
    InventoryMovement,
    InventoryPostingCounter,
    InventoryStockBalance,
)
from didban.persistence.journal_models import Journal

InboundKind = Literal[
    "opening", "purchase_receipt", "sales_return", "transfer_in", "adjustment_in",
    "quarantine", "release",
]
OutboundKind = Literal[
    "purchase_return", "sales_issue", "transfer_out", "adjustment_out",
    "quarantine", "release",
]
StockState = Literal["available", "in_transit", "quarantined"]

_INBOUND: Final = frozenset(
    (
        "opening",
        "purchase_receipt",
        "sales_return",
        "transfer_in",
        "adjustment_in",
        "quarantine",
        "release",
    )
)
_OUTBOUND: Final = frozenset(
    ("purchase_return", "sales_issue", "transfer_out", "adjustment_out", "quarantine", "release")
)
_STATE_CHANGE: Final = frozenset(("quarantine", "release"))
_MAX_QUANTITY: Final = Decimal("1e18")
_MAX_VALUE: Final = Decimal("1e24")
# Quantities have at most 18 whole digits and 6 decimals; sums stay exact well within this.
_PRECISION: Final = 50
_HALF: Final = Fraction(1, 2)


@dataclass(frozen=True, slots=True)
class StockPosition:
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    stock_state: StockState = "available"


@dataclass(frozen=True, slots=True)
class StockSource:
    kind: str
    document_id: uuid.UUID
    line_id: uuid.UUID
    document_date: date
    journal_id: uuid.UUID | None
    posted_by: uuid.UUID


@dataclass(frozen=True, slots=True)
class LandedCostShare:
    adjustment_id: uuid.UUID
    journal_id: uuid.UUID
    value_irr: Decimal


@dataclass(frozen=True, slots=True)
class LayerConsumption:
    """One layer's share of an issue, with its original acquisition evidence."""

    layer_id: uuid.UUID
    quantity: Decimal
    value_irr: Decimal
    received_on: date
    source_kind: str
    source_line_id: uuid.UUID
    journal_id: uuid.UUID | None
    landed_cost: LandedCostShare | None = None
    moved: bool = False

    @property
    def receipt_value_irr(self) -> Decimal:
        return self.value_irr - (self.landed_cost.value_irr if self.landed_cost else 0)


@dataclass(frozen=True, slots=True)
class PostedMovement:
    movement_id: uuid.UUID
    posting_sequence: int
    quantity: Decimal
    value_irr: Decimal
    consumptions: tuple[LayerConsumption, ...] = ()


class LaterStockIssueError(ConflictError):
    """A later issue is already posted for the stock position (D34)."""

    def __init__(
        self,
        *,
        source_kind: str,
        source_document_id: uuid.UUID,
        document_date: date,
        journal_number: str | None,
    ) -> None:
        blocking = f"stock issue {journal_number}" if journal_number else "a stock issue"
        super().__init__(
            f"{blocking} dated {document_date.isoformat()} is already posted for this stock",
            field_name="document_date",
        )
        self.source_kind = source_kind
        self.source_document_id = source_document_id
        self.document_date = document_date
        self.journal_number = journal_number


@dataclass(frozen=True, slots=True)
class _CapitalizedCost:
    adjustment: InventoryLayerAdjustment
    value_irr: Decimal
    quantity: Decimal
    consumed_value_irr: Decimal

    @property
    def remaining_value_irr(self) -> Decimal:
        return self.value_irr - self.consumed_value_irr


@dataclass(frozen=True, slots=True)
class _OpenLayer:
    layer: InventoryCostLayer
    price_corrections: tuple[InventoryLayerAdjustment, ...]
    source_kind: str
    source_line_id: uuid.UUID
    journal_id: uuid.UUID | None
    consumed_quantity: Decimal
    consumed_value_irr: Decimal
    remaining_quantity: Decimal
    remaining_value_irr: Decimal
    landed_cost: _CapitalizedCost | None


def lock_stock_items(
    session: Session, company_id: uuid.UUID, warehouse_id: uuid.UUID, item_ids: Iterable[uuid.UUID]
) -> None:
    """Serialize stock writes by physical warehouse and item across documents."""
    for item_id in sorted(set(item_ids)):
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:stock, 0))"),
            {"stock": f"didban.inventory.stock:{company_id}:{warehouse_id}:{item_id}"},
        )


def next_posting_sequence(session: Session, company_id: uuid.UUID) -> int:
    """Take the next company posting sequence; the counter row stays locked until commit."""
    statement = (
        insert(InventoryPostingCounter)
        .values(company_id=company_id, last_sequence=1)
        .on_conflict_do_update(
            index_elements=[InventoryPostingCounter.company_id],
            set_={"last_sequence": InventoryPostingCounter.last_sequence + 1},
        )
        .returning(InventoryPostingCounter.last_sequence)
    )
    sequence = session.scalar(statement)
    if sequence is None:
        raise ConflictError("the inventory posting sequence could not be allocated")
    return int(sequence)


def current_profile(
    session: Session, company_id: uuid.UUID, item_id: uuid.UUID
) -> InventoryItemProfile:
    """Return the latest profile version; postings never create one (D37)."""
    profile = session.scalar(
        select(InventoryItemProfile)
        .where(
            InventoryItemProfile.company_id == company_id,
            InventoryItemProfile.item_id == item_id,
        )
        .order_by(InventoryItemProfile.version.desc())
        .limit(1)
    )
    if profile is None:
        raise ConflictError("the item has no inventory profile", field_name="item_id")
    return profile


def reject_later_issue(
    session: Session, company_id: uuid.UUID, position: StockPosition, document_date: date
) -> None:
    """Reject an entry dated before a later posted issue for the position (D34)."""
    blocking = session.execute(
        select(
            InventoryMovement.source_kind,
            InventoryMovement.source_document_id,
            InventoryMovement.document_date,
            Journal.number,
        )
        .outerjoin(
            Journal,
            and_(
                Journal.company_id == InventoryMovement.company_id,
                Journal.id == InventoryMovement.journal_id,
            ),
        )
        .where(
            *_position_filter(InventoryMovement, company_id, position),
            InventoryMovement.ownership == "owned",
            InventoryMovement.direction == "out",
            InventoryMovement.document_date > document_date,
        )
        .order_by(InventoryMovement.document_date, InventoryMovement.posting_sequence)
        .limit(1)
    ).first()
    if blocking is not None:
        raise LaterStockIssueError(
            source_kind=blocking.source_kind,
            source_document_id=blocking.source_document_id,
            document_date=blocking.document_date,
            journal_number=blocking.number,
        )


def post_inbound(
    session: Session,
    *,
    company_id: uuid.UUID,
    kind: InboundKind,
    position: StockPosition,
    source: StockSource,
    quantity: Decimal,
    value_irr: Decimal,
    counterpart_movement_id: uuid.UUID | None = None,
    returned_layer_id: uuid.UUID | None = None,
) -> PostedMovement:
    """Post an owned inbound movement, open its FIFO layer and raise the balance.

    A transfer receipt names its outbound counterpart; other receipts never do.
    """
    if kind not in _INBOUND:
        raise InvalidInputError("unsupported inbound movement kind", field_name="kind")
    if (returned_layer_id is not None) != (kind == "sales_return"):
        raise InvalidInputError("a sales return requires its original issue", field_name="kind")
    if (counterpart_movement_id is not None) != (
        kind == "transfer_in" or kind in _STATE_CHANGE
    ):
        raise InvalidInputError(
            "only a transfer receipt names its outbound counterpart",
            field_name="counterpart_movement_id",
        )
    lock_stock_items(session, company_id, position.warehouse_id, (position.item_id,))
    profile = current_profile(session, company_id, position.item_id)
    _validate_lot(profile, position)
    exact_quantity = _valid_quantity(quantity, profile)
    exact_value = _valid_value(value_irr)
    reject_later_issue(session, company_id, position, source.document_date)

    sequence = next_posting_sequence(session, company_id)
    if profile.tracks_serials:
        _check_serial_posting(session, company_id, position, source.document_date, direction="in")
    movement = _movement(
        company_id, kind, "in", position, source, profile, sequence, exact_quantity, exact_value
    )
    movement.counterpart_movement_id = counterpart_movement_id
    origin = None
    if returned_layer_id is not None:
        origin = session.get(InventoryCostLayer, returned_layer_id)
        if origin is None or origin.company_id != company_id or origin.item_id != position.item_id:
            raise ConflictError("the original sales return layer is unavailable")
    session.add(movement)
    session.flush()
    if counterpart_movement_id is None:
        session.add(
            InventoryCostLayer(
                id=uuid.uuid4(),
                company_id=company_id,
                movement_id=movement.id,
                item_id=position.item_id,
                warehouse_id=position.warehouse_id,
                branch_id=position.branch_id,
                lot_id=position.lot_id,
                stock_state=position.stock_state,
                received_on=source.document_date,
                posting_sequence=sequence,
                quantity=exact_quantity,
                value_irr=exact_value,
                origin_layer_id=origin.id if origin is not None else None,
                fifo_root_layer_id=(origin.fifo_root_layer_id or origin.id) if origin else None,
                accounting_movement_id=origin.accounting_movement_id if origin else None,
            )
        )
    else:
        _receive_moved_layers(session, movement, counterpart_movement_id)
    _raise_balance(session, company_id, position, exact_quantity, exact_value, sequence)
    session.flush()
    return PostedMovement(movement.id, sequence, exact_quantity, exact_value)


def validate_opening(
    session: Session, company_id: uuid.UUID, position: StockPosition,
    document_date: date, quantity: Decimal,
) -> None:
    profile = current_profile(session, company_id, position.item_id)
    _validate_lot(profile, position)
    _valid_quantity(quantity, profile, "stock_quantity")
    reject_later_issue(session, company_id, position, document_date)


def post_consigned(
    session: Session, *, company_id: uuid.UUID, position: StockPosition,
    source: StockSource, owner_id: uuid.UUID, direction: Literal["in", "out"], quantity: Decimal,
) -> InventoryMovement:
    """Keep held-for-others quantities outside valued stock and FIFO consumption."""
    lock_stock_items(session, company_id, position.warehouse_id, (position.item_id,))
    profile = current_profile(session, company_id, position.item_id)
    _validate_lot(profile, position)
    quantity = _valid_quantity(quantity, profile)
    sequence = next_posting_sequence(session, company_id)
    if profile.tracks_serials:
        _check_serial_posting(
            session, company_id, position, source.document_date, direction=direction,
        )
    value = Decimal(0)
    movement = _movement(
        company_id, "adjustment_in" if direction == "in" else "adjustment_out",
        direction, position, source, profile, sequence, quantity, value,
    )
    movement.ownership = "consigned"
    movement.owner_id = owner_id
    session.add(movement)
    update = _raise_balance if direction == "in" else _lower_balance
    update(session, company_id, position, quantity, value, sequence, ownership="consigned")
    session.flush()
    return movement


def _receive_moved_layers(
    session: Session, inbound: InventoryMovement, outbound_id: uuid.UUID
) -> None:
    layer, used = InventoryCostLayer, InventoryLayerConsumption
    landed = InventoryLandedCostConsumption
    company = inbound.company_id
    rows = session.execute(
        select(layer, used, landed)
        .join_from(
            used, layer, and_(layer.company_id == used.company_id, layer.id == used.layer_id)
        )
        .outerjoin(
            landed,
            and_(landed.company_id == used.company_id, landed.movement_id == used.movement_id,
                 landed.layer_id == used.layer_id),
        )
        .where(used.company_id == company, used.movement_id == outbound_id)
        .order_by(layer.received_on, layer.posting_sequence, layer.movement_position)
    ).all()
    if (
        sum((used.quantity for _, used, _ in rows), Decimal(0)) != inbound.quantity
        or sum((used.value_irr for _, used, _ in rows), Decimal(0)) != inbound.value_irr
    ):
        raise ConflictError(
            "the stock receipt must match the outgoing layers", field_name="quantity"
        )
    costs = []
    for index, (prior, used, landed) in enumerate(rows, start=1):
        layer_id = uuid.uuid4()
        session.add(InventoryCostLayer(
            id=layer_id, company_id=company, movement_id=inbound.id,
            item_id=inbound.item_id, warehouse_id=inbound.warehouse_id, branch_id=inbound.branch_id,
            lot_id=inbound.lot_id, stock_state=inbound.stock_state, received_on=prior.received_on,
            posting_sequence=inbound.posting_sequence, movement_position=index,
            quantity=used.quantity,
            value_irr=used.value_irr - (landed.value_irr if landed is not None else 0),
            origin_layer_id=prior.id, fifo_root_layer_id=prior.fifo_root_layer_id or prior.id,
            accounting_movement_id=(inbound.id if inbound.source_kind == "purchase_transit_arrival"
                                    else prior.accounting_movement_id),
        ))
        if landed is not None:
            costs.append(InventoryCarriedLandedCost(
                company_id=company, layer_id=layer_id, adjustment_id=landed.adjustment_id,
                value_irr=landed.value_irr,
            ))
    if costs:
        session.flush()
        session.add_all(costs)


def plan_outbound(
    session: Session,
    *,
    company_id: uuid.UUID,
    document_date: date,
    lines: Sequence[tuple[StockPosition, Decimal]],
    transfer_document_id: uuid.UUID | None = None,
    transfer_source_line_id: uuid.UUID | None = None,
) -> tuple[tuple[LayerConsumption, ...], ...]:
    """Plan the FIFO consumption of document lines in order without writing.

    Later lines of the same position consume after earlier ones, exactly as posting
    the lines one by one with ``post_outbound`` would.
    """
    by_warehouse: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for position, _ in lines:
        by_warehouse[position.warehouse_id].add(position.item_id)
    for warehouse_id in sorted(by_warehouse):
        lock_stock_items(session, company_id, warehouse_id, by_warehouse[warehouse_id])

    states: dict[StockPosition, dict[uuid.UUID, _OpenLayer]] = {}
    planned: list[tuple[LayerConsumption, ...]] = []
    for index, (position, quantity) in enumerate(lines):
        field = f"lines.{index}.quantity"
        profile = current_profile(session, company_id, position.item_id)
        _validate_lot(profile, position)
        exact_quantity = _valid_quantity(quantity, profile, field)
        if position not in states:
            reject_later_issue(session, company_id, position, document_date)
            states[position] = _open_layers(session, company_id, position, document_date,
                                                transfer_document_id,
                                                transfer_source_line_id=transfer_source_line_id)
        try:
            planned.append(_consume(states[position], exact_quantity, document_date))
        except InsufficientStockError as exc:
            raise InvalidInputError("insufficient eligible FIFO stock", field_name=field) from exc
    return tuple(planned)


def transfer(
    session: Session,
    *,
    company_id: uuid.UUID,
    source: StockPosition,
    destination: StockPosition,
    document: StockSource,
    quantity: Decimal,
) -> tuple[PostedMovement, PostedMovement]:
    """Move FIFO-valued stock between warehouses atomically via in-transit stock."""
    if source.item_id != destination.item_id:
        raise InvalidInputError(
            "transfer item must be the same at both warehouses", field_name="item_id"
        )
    if source.warehouse_id == destination.warehouse_id:
        raise InvalidInputError("transfer warehouses must be different", field_name="warehouse_id")
    for warehouse_id in sorted({source.warehouse_id, destination.warehouse_id}):
        lock_stock_items(session, company_id, warehouse_id, (source.item_id,))
    outbound = post_outbound(
        session,
        company_id=company_id,
        kind="transfer_out",
        position=source,
        source=document,
        quantity=quantity,
    )
    transit_position = StockPosition(
        destination.item_id,
        destination.warehouse_id,
        destination.branch_id,
        destination.lot_id,
        "in_transit",
    )
    inbound = post_inbound(
        session,
        company_id=company_id,
        kind="transfer_in",
        position=transit_position,
        source=document,
        quantity=quantity,
        value_irr=outbound.value_irr,
        counterpart_movement_id=outbound.movement_id,
    )
    return outbound, inbound


def complete_transfer(
    session: Session,
    *,
    company_id: uuid.UUID,
    transit: StockPosition,
    destination: StockPosition,
    document: StockSource,
    quantity: Decimal,
) -> tuple[PostedMovement, PostedMovement]:
    """Receive in-transit stock into the destination warehouse."""
    if transit.stock_state != "in_transit":
        raise InvalidInputError(
            "source transfer position must be in transit", field_name="stock_state"
        )
    if destination.stock_state != "available":
        raise InvalidInputError(
            "destination transfer position must be available", field_name="stock_state"
        )
    if (transit.item_id, transit.branch_id, transit.lot_id) != (
        destination.item_id, destination.branch_id, destination.lot_id
    ):
        raise InvalidInputError(
            "transfer receipt must preserve its stock position", field_name="item_id"
        )
    for warehouse_id in sorted({transit.warehouse_id, destination.warehouse_id}):
        lock_stock_items(session, company_id, warehouse_id, (transit.item_id,))
    receive_document = StockSource(
        kind=f"{document.kind}:complete",
        document_id=document.document_id,
        line_id=document.line_id,
        document_date=document.document_date,
        journal_id=document.journal_id,
        posted_by=document.posted_by,
    )
    outbound = post_outbound(
        session,
        company_id=company_id,
        kind="transfer_out",
        position=transit,
        source=receive_document,
        quantity=quantity,
        transfer_document_id=document.document_id,
        transfer_source_kind=document.kind,
    )
    inbound = post_inbound(
        session,
        company_id=company_id,
        kind="transfer_in",
        position=destination,
        source=receive_document,
        quantity=quantity,
        value_irr=outbound.value_irr,
        counterpart_movement_id=outbound.movement_id,
    )
    return outbound, inbound


def change_state(
    session: Session,
    *,
    company_id: uuid.UUID,
    item_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    branch_id: uuid.UUID | None,
    lot_id: uuid.UUID | None,
    from_state: Literal["available", "quarantined"],
    to_state: Literal["available", "quarantined"],
    source: StockSource,
    quantity: Decimal,
) -> tuple[PostedMovement, PostedMovement]:
    """Move owned stock between available and quarantined states (D04)."""
    if from_state == to_state:
        raise InvalidInputError("stock states must be different", field_name="stock_state")
    kind: Literal["quarantine", "release"] = (
        "quarantine" if to_state == "quarantined" else "release"
    )
    source_position = StockPosition(item_id, warehouse_id, branch_id, lot_id, from_state)
    destination_position = StockPosition(item_id, warehouse_id, branch_id, lot_id, to_state)
    outbound = post_outbound(
        session,
        company_id=company_id,
        kind=kind,
        position=source_position,
        source=StockSource(
            kind=f"{source.kind}:out",
            document_id=source.document_id,
            line_id=source.line_id,
            document_date=source.document_date,
            journal_id=None,
            posted_by=source.posted_by,
        ),
        quantity=quantity,
    )
    inbound = post_inbound(
        session,
        company_id=company_id,
        kind=kind,
        position=destination_position,
        source=StockSource(
            kind=f"{source.kind}:in",
            document_id=source.document_id,
            line_id=source.line_id,
            document_date=source.document_date,
            journal_id=None,
            posted_by=source.posted_by,
        ),
        quantity=quantity,
        value_irr=outbound.value_irr,
        counterpart_movement_id=outbound.movement_id,
    )
    return outbound, inbound


def post_outbound(
    session: Session,
    *,
    company_id: uuid.UUID,
    kind: OutboundKind,
    position: StockPosition,
    source: StockSource,
    quantity: Decimal,
    transfer_document_id: uuid.UUID | None = None,
    reverses_opening: InventoryMovement | None = None,
    transfer_source_kind: str | None = None,
    transfer_source_line_id: uuid.UUID | None = None,
) -> PostedMovement:
    """Post an owned outbound movement valued by FIFO consumption with D33 rounding."""
    if kind not in _OUTBOUND:
        raise InvalidInputError("unsupported outbound movement kind", field_name="kind")
    lock_stock_items(session, company_id, position.warehouse_id, (position.item_id,))
    profile = current_profile(session, company_id, position.item_id)
    _validate_lot(profile, position)
    exact_quantity = _valid_quantity(quantity, profile)
    reject_later_issue(session, company_id, position, source.document_date)

    open_layers = _open_layers(
        session, company_id, position, source.document_date, transfer_document_id,
        transfer_source_kind, transfer_source_line_id,
    )
    if reverses_opening is not None:
        layer_id = session.scalar(select(InventoryCostLayer.id).where(
            InventoryCostLayer.company_id == company_id,
            InventoryCostLayer.movement_id == reverses_opening.id,
        ))
        layer = open_layers.get(layer_id) if layer_id else None
        if layer_id is None or layer is None or layer.remaining_quantity != exact_quantity:
            raise ConflictError("release the opening stock's dependent movements before reversal")
        open_layers = {layer_id: layer}
    try:
        consumptions = _consume(open_layers, exact_quantity, source.document_date)
    except InsufficientStockError as exc:
        raise InvalidInputError("insufficient eligible FIFO stock", field_name="quantity") from exc
    exact_value = sum((entry.value_irr for entry in consumptions), Decimal(0))
    if reverses_opening is not None and exact_value != reverses_opening.value_irr:
        raise ConflictError("the opening stock no longer has its original carrying value")

    sequence = next_posting_sequence(session, company_id)
    if profile.tracks_serials:
        _check_serial_posting(session, company_id, position, source.document_date, direction="out")
    movement = _movement(
        company_id, kind, "out", position, source, profile, sequence, exact_quantity, exact_value
    )
    if reverses_opening is not None:
        movement.reverses_movement_id = reverses_opening.id
    session.add(movement)
    session.flush()
    session.add_all(
        InventoryLayerConsumption(
            company_id=company_id,
            movement_id=movement.id,
            layer_id=entry.layer_id,
            item_id=position.item_id,
            warehouse_id=position.warehouse_id,
            quantity=entry.quantity,
            value_irr=entry.value_irr,
        )
        for entry in consumptions
    )
    landed_consumptions = [
        InventoryLandedCostConsumption(
            company_id=company_id, movement_id=movement.id, layer_id=entry.layer_id,
            adjustment_id=entry.landed_cost.adjustment_id, value_irr=entry.landed_cost.value_irr,
        )
        for entry in consumptions if entry.landed_cost and entry.landed_cost.value_irr > 0
    ]
    if landed_consumptions:
        session.flush()
        session.add_all(landed_consumptions)
    _lower_balance(session, company_id, position, exact_quantity, exact_value, sequence)
    session.flush()
    return PostedMovement(movement.id, sequence, exact_quantity, exact_value, consumptions)


def reverse_opening(
    session: Session, *, original: InventoryMovement, position: StockPosition, source: StockSource,
) -> None:
    post_outbound(
        session, company_id=original.company_id, kind="adjustment_out", position=position,
        source=source, quantity=original.quantity, reverses_opening=original,
    )


def _validate_lot(profile: InventoryItemProfile, position: StockPosition) -> None:
    if profile.tracks_lots and position.lot_id is None:
        label = "serial number" if profile.tracks_serials else "lot"
        raise InvalidInputError(f"the item requires a {label}", field_name="lot_id")
    if not profile.tracks_lots and position.lot_id is not None:
        raise InvalidInputError("the item does not track lots", field_name="lot_id")


def _valid_quantity(
    quantity: Decimal, profile: InventoryItemProfile, field_name: str = "quantity"
) -> Decimal:
    if not quantity.is_finite() or quantity <= 0 or quantity >= _MAX_QUANTITY:
        raise InvalidInputError("stock quantity must be positive", field_name=field_name)
    if profile.tracks_serials and quantity != 1:
        raise InvalidInputError("post one unit per serial number", field_name=field_name)
    with localcontext(prec=_PRECISION):
        exact = quantity.quantize(Decimal(1).scaleb(-profile.quantity_scale))
    if exact != quantity:
        raise InvalidInputError(
            f"stock quantity allows at most {profile.quantity_scale} decimal places",
            field_name=field_name,
        )
    return exact


def _check_serial_posting(
    session: Session, company_id: uuid.UUID, position: StockPosition, day: date, *,
    direction: Literal["in", "out"],
) -> None:
    # The company posting counter already serializes writes across warehouses.
    movement = InventoryMovement
    later = session.scalar(select(movement.id).where(
        movement.company_id == company_id, movement.item_id == position.item_id,
        movement.lot_id == position.lot_id, movement.document_date > day,
    ).limit(1))
    if later is not None:
        raise ConflictError(
            "a later movement already exists for this serial number", field_name="lot_id",
        )
    if direction == "in":
        balance = InventoryStockBalance
        present = session.scalar(select(balance.id).where(
            balance.company_id == company_id, balance.item_id == position.item_id,
            balance.lot_id == position.lot_id, balance.quantity > 0,
        ).limit(1))
        if present is not None:
            raise ConflictError("this serial number is already in stock", field_name="lot_id")


def _valid_value(value_irr: Decimal) -> Decimal:
    if not value_irr.is_finite() or value_irr < 0 or value_irr >= _MAX_VALUE:
        raise InvalidInputError(
            "stock value must be a nonnegative rial amount", field_name="value_irr"
        )
    if value_irr != value_irr.to_integral_value():
        raise InvalidInputError("stock value must be a whole rial amount", field_name="value_irr")
    return Decimal(int(value_irr))


_PositionModel = type[InventoryMovement] | type[InventoryCostLayer] | type[InventoryStockBalance]


def _position_filter(
    model: _PositionModel, company_id: uuid.UUID, position: StockPosition
) -> tuple[ColumnElement[bool], ...]:
    return (
        model.company_id == company_id,
        model.item_id == position.item_id,
        model.warehouse_id == position.warehouse_id,
        model.branch_id.is_not_distinct_from(position.branch_id),
        model.lot_id.is_not_distinct_from(position.lot_id),
        model.stock_state == position.stock_state,
    )


def _open_layers(
    session: Session, company_id: uuid.UUID, position: StockPosition, document_date: date,
    transfer_document_id: uuid.UUID | None = None,
    transfer_source_kind: str | None = None,
    transfer_source_line_id: uuid.UUID | None = None,
) -> dict[uuid.UUID, _OpenLayer]:
    """Load the position's layers received by the cutoff with their consumed totals."""
    consumed = (
        select(
            InventoryLayerConsumption.layer_id,
            func.sum(InventoryLayerConsumption.quantity).label("quantity"),
            func.sum(InventoryLayerConsumption.value_irr).label("value_irr"),
        )
        .where(
            InventoryLayerConsumption.company_id == company_id,
            InventoryLayerConsumption.item_id == position.item_id,
            InventoryLayerConsumption.warehouse_id == position.warehouse_id,
        )
        .group_by(InventoryLayerConsumption.layer_id)
        .subquery()
    )
    root = aliased(InventoryCostLayer)
    origin = aliased(InventoryMovement)
    query = (
        select(
            InventoryCostLayer,
            origin.source_kind,
            origin.source_line_id,
            origin.journal_id,
            func.coalesce(consumed.c.quantity, 0),
            func.coalesce(consumed.c.value_irr, 0),
        )
        .join_from(
            InventoryCostLayer,
            root,
            and_(
                root.company_id == InventoryCostLayer.company_id,
                root.id == func.coalesce(
                    InventoryCostLayer.fifo_root_layer_id, InventoryCostLayer.id
                ),
            ),
        )
        .join(origin, and_(origin.company_id == root.company_id, origin.id == root.movement_id))
        .join(
            InventoryMovement,
            and_(
                InventoryMovement.company_id == InventoryCostLayer.company_id,
                InventoryMovement.id == InventoryCostLayer.movement_id,
            ),
        )
        .outerjoin(consumed, consumed.c.layer_id == InventoryCostLayer.id)
        .where(
            *_position_filter(InventoryCostLayer, company_id, position),
            InventoryMovement.document_date <= document_date,
        )
        .order_by(
            InventoryCostLayer.received_on, root.posting_sequence,
            InventoryCostLayer.posting_sequence, InventoryCostLayer.movement_position,
        )
    )
    if transfer_document_id is not None:
        query = query.where(InventoryMovement.source_document_id == transfer_document_id)
    if transfer_source_line_id is not None:
        query = query.where(InventoryMovement.source_line_id == transfer_source_line_id)
    if transfer_source_kind is not None:
        query = query.where(InventoryMovement.source_kind == transfer_source_kind)
    rows = session.execute(query).all()

    layer_ids = {layer.id for layer, *_ in rows}
    capitalized = _layer_landed_costs(session, company_id, layer_ids)
    corrections = defaultdict(list)
    adjustment = InventoryLayerAdjustment
    for item in session.scalars(
        select(adjustment).where(
            adjustment.company_id == company_id,
            adjustment.layer_id.in_(layer_ids),
            adjustment.adjustment_kind == "price_correction",
            adjustment.source_kind.in_(PURCHASE_COST_SOURCES),
            adjustment.remaining_share_irr != 0,
        )
    ):
        corrections[item.layer_id].append(item)
    layers: dict[uuid.UUID, _OpenLayer] = {}
    with localcontext(prec=_PRECISION):
        for layer, source_kind, source_line_id, journal_id, used_quantity, used_value in rows:
            remaining_quantity = layer.quantity - Decimal(used_quantity)
            cost = capitalized.get(layer.id)
            price_corrections = tuple(corrections.get(layer.id, ()))
            base_value = layer.value_irr + sum(
                item.remaining_share_irr for item in price_corrections
            )
            total_value = base_value + (cost.value_irr if cost else 0)
            remaining_value = total_value - Decimal(used_value)
            if (
                remaining_quantity < 0
                or remaining_value < 0
                or (remaining_quantity == 0 and remaining_value != 0)
                or (
                    cost is not None
                    and (
                        not remaining_quantity <= cost.quantity <= layer.quantity
                        or not 0 <= cost.remaining_value_irr <= remaining_value
                        or not 0 <= Decimal(used_value) - cost.consumed_value_irr <= base_value
                    )
                )
            ):
                raise ConflictError("posted FIFO stock layer is inconsistent")
            if remaining_quantity > 0:
                layers[layer.id] = _OpenLayer(
                    layer,
                    price_corrections,
                    source_kind,
                    source_line_id,
                    journal_id,
                    Decimal(used_quantity),
                    Decimal(used_value),
                    remaining_quantity,
                    remaining_value,
                    cost,
                )
    return layers


def _layer_landed_costs(
    session: Session, company_id: uuid.UUID, layer_ids: set[uuid.UUID]
) -> dict[uuid.UUID, _CapitalizedCost]:
    if not layer_ids:
        return {}
    adjustment, consumed = InventoryLayerAdjustment, InventoryLandedCostConsumption
    rows = session.execute(
        select(adjustment, func.coalesce(func.sum(consumed.value_irr), 0))
        .outerjoin(
            consumed,
            and_(consumed.company_id == adjustment.company_id,
                 consumed.adjustment_id == adjustment.id, consumed.layer_id == adjustment.layer_id),
        )
        .where(adjustment.company_id == company_id, adjustment.layer_id.in_(layer_ids),
               adjustment.remaining_share_irr != 0,
               ~and_(adjustment.adjustment_kind == "price_correction",
                     adjustment.source_kind.in_(PURCHASE_COST_SOURCES)))
        .group_by(adjustment.id)
    )
    result = {}
    for record, used in rows:
        if (
            record.adjustment_kind != "landed_cost" or record.capitalized_quantity is None
            or record.remaining_share_irr <= 0 or record.layer_id in result
        ):
            raise ConflictError("the layer has unsupported cost adjustment evidence")
        result[record.layer_id] = _CapitalizedCost(
            record, record.remaining_share_irr, record.capitalized_quantity, used
        )
    carried, layer = InventoryCarriedLandedCost, InventoryCostLayer
    rows = session.execute(
        select(carried.layer_id, adjustment, carried.value_irr, layer.quantity,
               func.coalesce(func.sum(consumed.value_irr), 0))
        .join_from(
            carried, adjustment,
            and_(adjustment.company_id == carried.company_id,
                 adjustment.id == carried.adjustment_id),
        )
        .join(layer, and_(layer.company_id == carried.company_id, layer.id == carried.layer_id))
        .outerjoin(
            consumed,
            and_(consumed.company_id == carried.company_id, consumed.layer_id == carried.layer_id,
                 consumed.adjustment_id == carried.adjustment_id),
        )
        .where(carried.company_id == company_id, carried.layer_id.in_(layer_ids))
        .group_by(carried.company_id, carried.layer_id, adjustment.id, layer.id)
    )
    for layer_id, record, amount, quantity, used in rows:
        if layer_id in result:
            raise ConflictError("the layer has overlapping landed cost evidence")
        result[layer_id] = _CapitalizedCost(record, amount, quantity, used)
    return result


def _consume(
    open_layers: dict[uuid.UUID, _OpenLayer], quantity: Decimal, document_date: date
) -> tuple[LayerConsumption, ...]:
    """Consume FIFO layers for one issue and advance the in-memory layer state."""
    shares = allocate_fifo(
        (
            FifoLayer(
                entry.layer.id,
                entry.layer.received_on,
                order,
                entry.remaining_quantity,
                Fraction(entry.remaining_value_irr),
            )
            for order, entry in enumerate(open_layers.values(), start=1)
        ),
        quantity,
    )
    consumptions: list[LayerConsumption] = []
    for share in shares:
        entry = open_layers[share.layer_id]
        consumption = _rounded_consumption(entry, share.quantity, document_date)
        consumptions.append(consumption)
        with localcontext(prec=_PRECISION):
            remaining_quantity = entry.remaining_quantity - share.quantity
            if remaining_quantity == 0:
                del open_layers[share.layer_id]
                continue
            landed = entry.landed_cost
            if landed is not None and consumption.landed_cost is not None:
                landed = replace(
                    landed,
                    consumed_value_irr=(
                        landed.consumed_value_irr + consumption.landed_cost.value_irr
                    ),
                )
            open_layers[share.layer_id] = replace(
                entry,
                consumed_quantity=entry.consumed_quantity + share.quantity,
                consumed_value_irr=entry.consumed_value_irr + consumption.value_irr,
                remaining_quantity=remaining_quantity,
                remaining_value_irr=entry.remaining_value_irr - consumption.value_irr,
                landed_cost=landed,
            )
    return tuple(consumptions)


def _rounded_consumption(
    entry: _OpenLayer, quantity: Decimal, document_date: date
) -> LayerConsumption:
    """Round the layer's cumulative consumed cost half up to a whole rial (D33)."""
    layer = entry.layer
    with localcontext(prec=_PRECISION):
        cumulative_quantity = entry.consumed_quantity + quantity
    proportion = Fraction(cumulative_quantity) / Fraction(layer.quantity)
    exact = Fraction(layer.value_irr) * proportion
    for correction in entry.price_corrections:
        if document_date < correction.document_date:
            raise ConflictError(
                "stock issue predates a posted price correction on this layer",
                field_name="document_date",
            )
        basis = Fraction(correction.capitalized_quantity or layer.quantity)
        consumed = basis - Fraction(entry.remaining_quantity) + Fraction(quantity)
        exact += Fraction(correction.remaining_share_irr) * consumed / basis
    landed = entry.landed_cost
    landed_exact = Fraction(0)
    if landed is not None:
        if document_date < landed.adjustment.document_date:
            raise ConflictError(
                "stock issue predates a posted landed cost on this layer",
                field_name="document_date",
            )
        consumed = (
            Fraction(landed.quantity) - Fraction(entry.remaining_quantity) + Fraction(quantity)
        )
        landed_exact = Fraction(landed.value_irr) * consumed / Fraction(
            landed.quantity
        )
    value = Decimal(math.floor(exact + landed_exact + _HALF)) - entry.consumed_value_irr
    if not 0 <= value <= entry.remaining_value_irr:
        raise ConflictError("posted FIFO stock layer is inconsistent")
    landed_share = None
    if landed is not None:
        target = Decimal(math.floor(landed_exact + _HALF)) - landed.consumed_value_irr
        # Reconcile whole rials to the rounded layer total within both remaining balances.
        base_remaining = entry.remaining_value_irr - landed.remaining_value_irr
        share = max(
            Decimal(0), value - base_remaining, min(target, landed.remaining_value_irr, value)
        )
        landed_share = LandedCostShare(landed.adjustment.id, landed.adjustment.journal_id, share)
    return LayerConsumption(
        layer_id=layer.id,
        quantity=quantity,
        value_irr=value,
        received_on=layer.received_on,
        source_kind=entry.source_kind,
        source_line_id=entry.source_line_id,
        journal_id=entry.journal_id,
        landed_cost=landed_share,
        moved=layer.fifo_root_layer_id is not None,
    )


def _movement(
    company_id: uuid.UUID,
    kind: str,
    direction: Literal["in", "out"],
    position: StockPosition,
    source: StockSource,
    profile: InventoryItemProfile,
    sequence: int,
    quantity: Decimal,
    value_irr: Decimal,
) -> InventoryMovement:
    return InventoryMovement(
        id=uuid.uuid4(),
        company_id=company_id,
        posting_sequence=sequence,
        movement_kind=kind,
        direction=direction,
        item_id=position.item_id,
        profile_version=profile.version,
        warehouse_id=position.warehouse_id,
        branch_id=position.branch_id,
        lot_id=position.lot_id,
        stock_state=position.stock_state,
        ownership="owned",
        document_date=source.document_date,
        quantity=quantity,
        value_irr=value_irr,
        source_kind=source.kind,
        source_document_id=source.document_id,
        source_line_id=source.line_id,
        journal_id=source.journal_id,
        posted_by=source.posted_by,
        posted_at=datetime.now(UTC),
    )


def _raise_balance(
    session: Session,
    company_id: uuid.UUID,
    position: StockPosition,
    quantity: Decimal,
    value_irr: Decimal,
    sequence: int,
    *,
    ownership: Literal["owned", "consigned"] = "owned",
) -> None:
    statement = insert(InventoryStockBalance).values(
        id=uuid.uuid4(),
        company_id=company_id,
        item_id=position.item_id,
        warehouse_id=position.warehouse_id,
        branch_id=position.branch_id,
        lot_id=position.lot_id,
        stock_state=position.stock_state,
        ownership=ownership,
        quantity=quantity,
        value_irr=value_irr,
        last_posting_sequence=sequence,
    )
    session.execute(
        statement.on_conflict_do_update(
            constraint="inventory_stock_balance_position",
            set_={
                "quantity": InventoryStockBalance.quantity + statement.excluded.quantity,
                "value_irr": InventoryStockBalance.value_irr + statement.excluded.value_irr,
                "last_posting_sequence": statement.excluded.last_posting_sequence,
                "updated_at": func.now(),
            },
        )
    )


def _lower_balance(
    session: Session,
    company_id: uuid.UUID,
    position: StockPosition,
    quantity: Decimal,
    value_irr: Decimal,
    sequence: int,
    *,
    ownership: Literal["owned", "consigned"] = "owned",
) -> None:
    balance = session.scalar(
        select(InventoryStockBalance)
        .where(
            *_position_filter(InventoryStockBalance, company_id, position),
            InventoryStockBalance.ownership == ownership,
        )
        .with_for_update()
    )
    with localcontext(prec=_PRECISION):
        if balance is None or balance.quantity < quantity or balance.value_irr < value_irr:
            raise ConflictError("the stock balance does not match its open FIFO layers")
        balance.quantity -= quantity
        balance.value_irr -= value_irr
    if balance.quantity == 0 and balance.value_irr != 0:
        raise ConflictError("the stock balance does not match its open FIFO layers")
    balance.last_posting_sequence = sequence
    balance.updated_at = datetime.now(UTC)
