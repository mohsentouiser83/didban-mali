"""Capture physical counts against immutable stock evidence at the count date."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal, cast

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.ledger import (
    LayerConsumption,
    StockPosition,
    current_profile,
    lock_stock_items,
    plan_outbound,
)
from didban.ledger.journal_inputs import digest, money, required_text
from didban.ledger.journal_references import branch_visible, require_branch
from didban.persistence.inventory_ledger_models import InventoryLot, InventoryMovement
from didban.persistence.stage2_models import InventoryStocktake, InventoryStocktakeLine
from didban.trade.documents import get_active_warehouse
from didban.trade.orders import lock_current_membership

CountState = Literal["available", "quarantined"]
CountStatus = Literal["draft", "confirmed", "adjusted", "legacy_draft", "legacy_posted"]
_Position = tuple[uuid.UUID, uuid.UUID | None, str]
_Snapshot = tuple[Decimal, int | None]
_EMPTY: _Snapshot = (Decimal(0), None)
MAX_QUANTITY = Decimal("1e18")
MAX_LINES = 500


@dataclass(frozen=True, slots=True)
class CountLine:
    item_id: uuid.UUID
    counted_quantity: Decimal
    expected_quantity: Decimal | None = None
    lot_id: uuid.UUID | None = None
    stock_state: CountState = "available"
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class CountInput:
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    count_date: date
    reference: str
    lines: tuple[CountLine, ...]


@dataclass(frozen=True, slots=True)
class CountRecord:
    stocktake: InventoryStocktake
    lines: tuple[InventoryStocktakeLine, ...]
    number: str | None = None

    @property
    def status(self) -> CountStatus:
        if not self.stocktake.ledger_based:
            return "legacy_posted" if self.stocktake.status == "posted" else "legacy_draft"
        if self.stocktake.status == "adjusted":
            return "adjusted"
        return "confirmed" if self.stocktake.status == "confirmed" else "draft"


@dataclass(frozen=True, slots=True)
class CountVariance:
    position: int
    difference_quantity: Decimal
    valuation_status: Literal["fifo", "needs_evidence", "unavailable"]
    value_irr: Decimal | None = None
    layers: tuple[LayerConsumption, ...] = ()
    limitation: str | None = None


def _record(session: Session, stocktake: InventoryStocktake) -> CountRecord:
    lines = session.scalars(
        select(InventoryStocktakeLine)
        .where(
            InventoryStocktakeLine.company_id == stocktake.company_id,
            InventoryStocktakeLine.stocktake_id == stocktake.id,
        )
        .order_by(InventoryStocktakeLine.position)
    )
    return CountRecord(stocktake, tuple(lines), numbering.document_number(
        session, stocktake.company_id, "stocktake", stocktake.id))


def _scoped(
    session: Session, access: CompanyAccess, stocktake_id: uuid.UUID, *, lock: bool = False
) -> InventoryStocktake:
    query = select(InventoryStocktake).where(
        InventoryStocktake.company_id == access.company_id,
        InventoryStocktake.id == stocktake_id,
    )
    if access.branch_scope != "all":
        query = query.where(InventoryStocktake.branch_id.in_(access.branch_ids))
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    stocktake = session.scalar(query)
    if stocktake is None:
        raise NotFoundError("stocktake not found")
    return stocktake


def _snapshot(
    session: Session, stocktake: InventoryStocktake, item_ids: set[uuid.UUID]
) -> dict[_Position, _Snapshot]:
    lock_stock_items(session, stocktake.company_id, stocktake.warehouse_id, item_ids)
    movement = InventoryMovement
    position = (movement.item_id, movement.lot_id, movement.stock_state)
    quantity = case((movement.direction == "out", -movement.quantity), else_=movement.quantity)
    return {
        (item_id, lot_id, stock_state): (balance, sequence)
        for item_id, lot_id, stock_state, balance, sequence in session.execute(
            select(*position, func.sum(quantity), func.max(movement.posting_sequence))
            .where(
                movement.company_id == stocktake.company_id,
                movement.warehouse_id == stocktake.warehouse_id,
                movement.branch_id.is_not_distinct_from(stocktake.branch_id),
                movement.item_id.in_(item_ids),
                movement.ownership == "owned",
                movement.document_date <= stocktake.count_date,
            )
            .group_by(*position)
        )
    }


def _count_lines(
    session: Session, stocktake: InventoryStocktake, lines: Sequence[CountLine]
) -> list[InventoryStocktakeLine]:
    snapshot = _snapshot(session, stocktake, {line.item_id for line in lines})
    rows: list[InventoryStocktakeLine] = []
    positions: set[_Position] = set()
    counted_serials: set[uuid.UUID] = set()
    for index, line in enumerate(lines):
        field = f"lines.{index}"
        position = (line.item_id, line.lot_id, line.stock_state)
        if position in positions:
            raise InvalidInputError("count each inventory position once", field_name=field)
        positions.add(position)
        profile = current_profile(session, stocktake.company_id, line.item_id)
        if profile.tracks_lots and line.lot_id is None:
            raise InvalidInputError("the item requires a lot", field_name=f"{field}.lot_id")
        if line.lot_id is not None:
            lot_id = session.scalar(
                select(InventoryLot.id).where(
                    InventoryLot.company_id == stocktake.company_id,
                    InventoryLot.id == line.lot_id,
                    InventoryLot.item_id == line.item_id,
                )
            )
            if lot_id is None:
                raise InvalidInputError("lot not found for this item", field_name=f"{field}.lot_id")
        counted = line.counted_quantity
        if not counted.is_finite() or not 0 <= counted < MAX_QUANTITY or (
            counted.quantize(Decimal(1).scaleb(-profile.quantity_scale)) != counted
        ):
            raise InvalidInputError(
                "counted quantity must follow the item's unit precision",
                field_name=f"{field}.counted_quantity",
            )
        if profile.tracks_serials and counted:
            if counted != 1 or line.lot_id in counted_serials:
                raise InvalidInputError(
                    "count each serial number once", field_name=f"{field}.counted_quantity",
                )
            if line.lot_id is not None:
                counted_serials.add(line.lot_id)
        expected, sequence = snapshot.get(position, _EMPTY)
        if expected < 0:
            raise ConflictError("stock at the count cutoff is inconsistent", field_name=field)
        if line.expected_quantity is not None and line.expected_quantity != expected:
            raise ConflictError(
                "stock at the count cutoff changed", field_name=f"{field}.expected_quantity"
            )
        reason = None
        if line.reason is not None or counted != expected:
            reason = required_text(line.reason or "", f"{field}.reason", maximum=500)
        rows.append(
            InventoryStocktakeLine(
                company_id=stocktake.company_id,
                stocktake_id=stocktake.id,
                position=index + 1,
                item_id=line.item_id,
                lot_id=line.lot_id,
                stock_state=line.stock_state,
                expected_quantity=expected,
                counted_quantity=counted,
                reason=reason,
                cutoff_posting_sequence=sequence,
            )
        )
    return rows


def create(
    session: Session, access: CompanyAccess, *, count: CountInput, request_key: str | None
) -> CountRecord:
    access = lock_current_membership(session, access)
    access.require("stocktakes", "create")
    access.require("warehouses", "view")
    if not 1 <= len(count.lines) <= MAX_LINES:
        raise InvalidInputError("provide up to 500 count lines", field_name="lines")
    warehouse = get_active_warehouse(session, access, count.warehouse_id)
    branch_id = count.branch_id if count.branch_id is not None else warehouse.branch_id
    if warehouse.branch_id is not None and branch_id != warehouse.branch_id:
        raise InvalidInputError("select the warehouse branch", field_name="branch_id")
    require_branch(session, access, branch_id, lock=True)
    reference = required_text(count.reference, "reference", maximum=120)
    key, request_hash = None, None
    if request_key is not None:
        key = required_text(request_key, "idempotency_key", maximum=120)
        request_hash = digest((
            warehouse.id, branch_id, count.count_date, reference,
            [
                (line.item_id, line.lot_id, line.stock_state, money(line.counted_quantity),
                 money(line.expected_quantity) if line.expected_quantity is not None else None,
                 line.reason)
                for line in count.lines
            ],
        ))
    row = session.scalar(
        insert(InventoryStocktake)
        .values(
            id=uuid.uuid4(), company_id=access.company_id, warehouse_id=warehouse.id,
            branch_id=branch_id, count_date=count.count_date, reference=reference, status="draft",
            version=1, ledger_based=True, request_key=key, request_digest=request_hash,
            created_by=access.actor.user_id,
        )
        .on_conflict_do_nothing(index_elements=["company_id", "request_key"])
        .returning(InventoryStocktake)
    )
    if row is None:
        saved = session.scalar(
            select(InventoryStocktake).where(
                InventoryStocktake.company_id == access.company_id,
                InventoryStocktake.request_key == key,
            )
        )
        if (
            saved is None
            or not branch_visible(access, saved.branch_id)
            or saved.created_by != access.actor.user_id
            or saved.request_digest != request_hash
        ):
            raise ConflictError("stocktake request is already in use", field_name="idempotency_key")
        return _record(session, saved)
    lines = _count_lines(session, row, count.lines)
    session.add_all(lines)
    record_audit(session, access, event="inventory.stocktake_created", detail={"id": str(row.id)})
    session.flush()
    return CountRecord(row, tuple(lines))


def list_counts(
    session: Session, access: CompanyAccess, limit: int, offset: int,
) -> list[CountRecord]:
    access.require("stocktakes", "view")
    query = select(InventoryStocktake).where(InventoryStocktake.company_id == access.company_id)
    if access.branch_scope != "all":
        query = query.where(InventoryStocktake.branch_id.in_(access.branch_ids))
    query = query.order_by(InventoryStocktake.created_at.desc(), InventoryStocktake.id)
    return [_record(session, row) for row in session.scalars(query.limit(limit).offset(offset))]


def get(session: Session, access: CompanyAccess, stocktake_id: uuid.UUID) -> CountRecord:
    access.require("stocktakes", "view")
    return _record(session, _scoped(session, access, stocktake_id))


def lock_count(session: Session, access: CompanyAccess, stocktake_id: uuid.UUID) -> CountRecord:
    stocktake = _scoped(session, access, stocktake_id, lock=True)
    if not stocktake.ledger_based:
        raise ConflictError("legacy counts do not have a verified inventory cutoff")
    return _record(session, stocktake)


def _check_cutoff(session: Session, record: CountRecord) -> None:
    if not record.stocktake.ledger_based:
        raise ConflictError("legacy counts do not have a verified inventory cutoff")
    actual = _snapshot(session, record.stocktake, {line.item_id for line in record.lines})
    for index, line in enumerate(record.lines):
        cutoff = (line.expected_quantity, line.cutoff_posting_sequence)
        if actual.get((line.item_id, line.lot_id, line.stock_state), _EMPTY) != cutoff:
            raise ConflictError(
                "stock at the count cutoff changed", field_name=f"lines.{index}.expected_quantity"
            )


def preview_variances(
    session: Session, access: CompanyAccess, stocktake_id: uuid.UUID
) -> tuple[CountVariance, ...]:
    record = get(session, access, stocktake_id)
    if record.status in ("confirmed", "adjusted"):
        return ()
    _check_cutoff(session, record)
    header = record.stocktake
    results = []
    for line in record.lines:
        difference = line.difference_quantity
        if difference == 0:
            continue
        if difference > 0:
            results.append(CountVariance(line.position, difference, "needs_evidence"))
            continue
        position = StockPosition(
            line.item_id, header.warehouse_id, header.branch_id, line.lot_id,
            cast(CountState, line.stock_state),
        )
        try:
            (layers,) = plan_outbound(
                session,
                company_id=header.company_id,
                document_date=header.count_date,
                lines=((position, -difference),),
            )
        except (ConflictError, InvalidInputError) as exc:
            results.append(CountVariance(
                line.position, difference, "unavailable", limitation=str(exc)
            ))
        else:
            value = sum((layer.value_irr for layer in layers), Decimal(0))
            results.append(CountVariance(line.position, difference, "fifo", value, layers))
    return tuple(results)


def check_current_count(session: Session, access: CompanyAccess, record: CountRecord) -> None:
    stocktake = record.stocktake
    warehouse = get_active_warehouse(session, access, stocktake.warehouse_id)
    if warehouse.branch_id is not None and warehouse.branch_id != stocktake.branch_id:
        raise ConflictError("stocktake warehouse branch changed", field_name="branch_id")
    require_branch(session, access, stocktake.branch_id, lock=True)
    _check_cutoff(session, record)


def confirm(
    session: Session, access: CompanyAccess, *, stocktake_id: uuid.UUID, version: int
) -> CountRecord:
    access = lock_current_membership(session, access)
    access.require("stocktakes", "approve")
    record = lock_count(session, access, stocktake_id)
    stocktake = record.stocktake
    if stocktake.status == "confirmed" and version == stocktake.version - 1:
        return record
    if version != stocktake.version or stocktake.status != "draft":
        raise ConflictError("stocktake version changed", field_name="version")
    check_current_count(session, access, record)
    for index, line in enumerate(record.lines):
        if line.expected_quantity != line.counted_quantity:
            raise ConflictError(
                "stocktake discrepancies require an approved inventory adjustment",
                field_name=f"lines.{index}.counted_quantity",
            )
    numbering.issue_document_number(
        session, access, "stocktake", stocktake.id, stocktake.count_date
    )
    stocktake.status = "confirmed"
    stocktake.version += 1
    stocktake.posted_by = access.actor.user_id
    stocktake.posted_at = datetime.now(UTC)
    record_audit(
        session, access, event="inventory.stocktake_confirmed", detail={"id": str(stocktake.id)},
    )
    session.flush()
    return _record(session, stocktake)
