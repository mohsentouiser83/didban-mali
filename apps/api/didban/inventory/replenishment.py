"""Plan stock replenishment from configured thresholds and the shared inventory ledger."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext

from sqlalchemy import Date, Select, and_, func, literal, or_, select, true
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.ledger import current_profile, lock_stock_items
from didban.inventory.reports import StockFilters, stock_balance_query
from didban.ledger.journal_inputs import digest, money
from didban.ledger.journal_references import branch_visible, require_branch
from didban.persistence.inventory_ledger_models import InventoryLot
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import Branch
from didban.persistence.stage2_models import InventoryReplenishmentPolicy
from didban.trade.documents import get_active_warehouse
from didban.trade.orders import lock_current_membership
from didban.trade.purchase_orders import open_supply_query

MAX_QUANTITY = Decimal("1e18")


@dataclass(frozen=True, slots=True)
class PolicyInput:
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    minimum_quantity: Decimal
    maximum_quantity: Decimal
    lead_time_days: int
    enabled: bool
    version: int | None


@dataclass(frozen=True, slots=True)
class PlanningRow:
    policy: InventoryReplenishmentPolicy
    on_hand_quantity: Decimal
    quarantined_quantity: Decimal
    reserved_quantity: Decimal
    sellable_quantity: Decimal
    uncovered_reservation_quantity: Decimal
    in_transit_quantity: Decimal
    open_purchase_quantity: Decimal
    scheduled_purchase_quantity: Decimal
    overdue_purchase_quantity: Decimal
    proposed_quantity: Decimal | None
    proposed_quantity_after_transfers: Decimal | None
    order_date: date
    planned_receipt_date: date

    @property
    def review_evidence(self) -> dict[str, str | int | bool | None]:
        return {
            **self._stock_evidence(),
            "purchase_commitments_included": True,
            "open_purchase_quantity": money(self.open_purchase_quantity),
            "scheduled_purchase_quantity": money(self.scheduled_purchase_quantity),
            "overdue_purchase_quantity": money(self.overdue_purchase_quantity),
        }

    def _stock_evidence(self) -> dict[str, str | int | bool | None]:
        current = self.proposed_quantity
        after_transfers = self.proposed_quantity_after_transfers
        return {
            "policy_id": str(self.policy.id),
            "policy_version": self.policy.version,
            "order_date": self.order_date.isoformat(),
            "planned_receipt_date": self.planned_receipt_date.isoformat(),
            "minimum_quantity": money(self.policy.minimum_quantity),
            "maximum_quantity": money(self.policy.maximum_quantity),
            "lead_time_days": self.policy.lead_time_days,
            "on_hand_quantity": money(self.on_hand_quantity),
            "quarantined_quantity": money(self.quarantined_quantity),
            "reserved_quantity": money(self.reserved_quantity),
            "sellable_quantity": money(self.sellable_quantity),
            "uncovered_reservation_quantity": money(self.uncovered_reservation_quantity),
            "in_transit_quantity": money(self.in_transit_quantity),
            "proposed_quantity": money(current) if current is not None else None,
            "proposed_quantity_after_transfers": (
                money(after_transfers) if after_transfers is not None else None
            ),
            "purchase_commitments_included": False,
            "transfer_arrivals_dated": False,
        }

    @property
    def review_digest(self) -> str:
        return digest(self.review_evidence)

    @property
    def legacy_review_digest(self) -> str | None:
        """Evidence issued before purchase schedules were included is valid only for zero supply."""
        return digest(self._stock_evidence()) if self.open_purchase_quantity == 0 else None


def _quantity(value: Decimal, scale: int, field_name: str) -> Decimal:
    if not value.is_finite() or not 0 <= value < MAX_QUANTITY:
        raise InvalidInputError("enter a nonnegative stock quantity", field_name=field_name)
    normalized = value.quantize(Decimal(1).scaleb(-scale))
    if normalized != value:
        raise InvalidInputError(
            f"stock quantity allows at most {scale} decimal places", field_name=field_name
        )
    return normalized


def save_policy(
    session: Session, access: CompanyAccess, value: PolicyInput, *, importing: bool = False,
) -> InventoryReplenishmentPolicy:
    access = lock_current_membership(session, access)
    access.require("replenishment", "create" if importing else "edit")
    if not 0 <= value.lead_time_days <= (date.max - datetime.now(UTC).date()).days:
        raise InvalidInputError("lead time is out of range", field_name="lead_time_days")
    warehouse = get_active_warehouse(session, access, value.warehouse_id)
    branch_id = value.branch_id if value.branch_id is not None else warehouse.branch_id
    if warehouse.branch_id is not None and warehouse.branch_id != branch_id:
        raise InvalidInputError("select the warehouse branch", field_name="branch_id")
    require_branch(session, access, branch_id, lock=True)
    item = session.scalar(
        select(MasterDataRecord)
        .where(
            MasterDataRecord.company_id == access.company_id,
            MasterDataRecord.id == value.item_id,
            MasterDataRecord.kind == "item",
            MasterDataRecord.is_active,
        )
        .with_for_update(read=True)
    )
    if item is None:
        raise InvalidInputError("active inventory item not found", field_name="item_id")

    lock_stock_items(session, access.company_id, value.warehouse_id, (value.item_id,))
    profile = current_profile(session, access.company_id, value.item_id)
    minimum = _quantity(value.minimum_quantity, profile.quantity_scale, "minimum_quantity")
    maximum = _quantity(value.maximum_quantity, profile.quantity_scale, "maximum_quantity")
    if maximum == 0 or maximum < minimum:
        raise InvalidInputError(
            "maximum must be positive and at least the minimum", field_name="maximum_quantity"
        )
    policy = session.scalar(
        select(InventoryReplenishmentPolicy)
        .where(
            InventoryReplenishmentPolicy.company_id == access.company_id,
            InventoryReplenishmentPolicy.warehouse_id == value.warehouse_id,
            InventoryReplenishmentPolicy.item_id == value.item_id,
            InventoryReplenishmentPolicy.branch_id.is_not_distinct_from(branch_id),
        )
        .with_for_update()
    )
    settings = (minimum, maximum, value.lead_time_days, value.enabled)
    if policy is None:
        if value.version is not None:
            raise ConflictError("replenishment policy version changed", field_name="version")
        policy = InventoryReplenishmentPolicy(
            id=uuid.uuid4(),
            company_id=access.company_id,
            item_id=value.item_id,
            warehouse_id=value.warehouse_id,
            branch_id=branch_id,
            version=1,
            minimum_quantity=minimum,
            maximum_quantity=maximum,
            lead_time_days=value.lead_time_days,
            enabled=value.enabled,
            updated_by=access.actor.user_id,
        )
        session.add(policy)
    else:
        unchanged = settings == (
            policy.minimum_quantity,
            policy.maximum_quantity,
            policy.lead_time_days,
            policy.enabled,
        )
        if value.version != policy.version:
            if value.version is None and policy.version == 1 and unchanged:
                return policy
            raise ConflictError("replenishment policy version changed", field_name="version")
        if unchanged:
            return policy
        policy.minimum_quantity = minimum
        policy.maximum_quantity = maximum
        policy.lead_time_days = value.lead_time_days
        policy.enabled = value.enabled
        policy.version += 1
        policy.updated_by = access.actor.user_id
        policy.updated_at = datetime.now(UTC)

    record_audit(
        session,
        access,
        event="inventory.replenishment_policy_saved",
        detail={
            "id": str(policy.id),
            "version": policy.version,
            "minimum_quantity": money(minimum),
            "maximum_quantity": money(maximum),
            "lead_time_days": value.lead_time_days,
            "enabled": value.enabled,
        },
    )
    session.flush()
    return policy


def require_policy_access(
    session: Session, access: CompanyAccess, policy_id: uuid.UUID,
) -> None:
    access.require("replenishment", "view")
    policy = session.scalar(
        select(InventoryReplenishmentPolicy).where(
            InventoryReplenishmentPolicy.company_id == access.company_id,
            InventoryReplenishmentPolicy.id == policy_id,
        )
    )
    if policy is None or not branch_visible(access, policy.branch_id):
        raise NotFoundError("replenishment policy not found")


def _policy_scope(
    access: CompanyAccess, warehouse_id: uuid.UUID | None
) -> Select[tuple[InventoryReplenishmentPolicy]]:
    policy = InventoryReplenishmentPolicy
    item = aliased(MasterDataRecord)
    warehouse = aliased(MasterDataRecord)
    query = (
        select(policy)
        .join(item, and_(item.company_id == policy.company_id, item.id == policy.item_id))
        .join(
            warehouse,
            and_(warehouse.company_id == policy.company_id, warehouse.id == policy.warehouse_id),
        )
        .outerjoin(
            Branch, and_(Branch.company_id == policy.company_id, Branch.id == policy.branch_id)
        )
        .where(
            policy.company_id == access.company_id,
            item.is_active,
            warehouse.is_active,
            or_(warehouse.branch_id.is_(None), warehouse.branch_id == policy.branch_id),
            or_(policy.branch_id.is_(None), Branch.is_active),
        )
        .order_by(policy.warehouse_id, policy.item_id, policy.branch_id)
    )
    if access.branch_scope != "all":
        query = query.where(policy.branch_id.in_(access.branch_ids))
    if warehouse_id is not None:
        query = query.where(policy.warehouse_id == warehouse_id)
    return query


def policies(
    session: Session,
    access: CompanyAccess,
    *,
    warehouse_id: uuid.UUID | None,
    limit: int,
    offset: int,
    item_id: uuid.UUID | None = None,
) -> tuple[InventoryReplenishmentPolicy, ...]:
    access.require("replenishment", "view")
    query = _policy_scope(access, warehouse_id)
    if item_id is not None:
        query = query.where(InventoryReplenishmentPolicy.item_id == item_id)
    return tuple(session.scalars(query.limit(limit).offset(offset)))


def _planning_row(
    policy: InventoryReplenishmentPolicy,
    on_hand: Decimal,
    quarantine: Decimal,
    reserved: Decimal,
    transit: Decimal,
    open_purchase: Decimal,
    scheduled: Decimal,
    overdue: Decimal,
    order_date: date,
) -> PlanningRow:
    with localcontext(prec=50):
        net = on_hand - quarantine - reserved
        confirmed = net + scheduled
        projected = confirmed + transit
        suggested = (
            policy.maximum_quantity - confirmed if confirmed < policy.minimum_quantity else None
        )
        after_transfers = (
            policy.maximum_quantity - projected if projected < policy.minimum_quantity else None
        )
    try:
        planned_receipt_date = order_date + timedelta(days=policy.lead_time_days)
    except OverflowError as exc:
        raise InvalidInputError(
            "planned receipt date is out of range", field_name="order_date"
        ) from exc
    return PlanningRow(
        policy,
        on_hand,
        quarantine,
        reserved,
        max(Decimal(0), net),
        max(Decimal(0), net.copy_negate()),
        transit,
        open_purchase,
        scheduled,
        overdue,
        suggested,
        after_transfers,
        order_date,
        planned_receipt_date,
    )


def planning(
    session: Session,
    access: CompanyAccess,
    *,
    warehouse_id: uuid.UUID | None,
    order_date: date,
    limit: int | None,
    offset: int,
    policy_id: uuid.UUID | None = None,
    item_id: uuid.UUID | None = None,
) -> tuple[PlanningRow, ...]:
    access.require("replenishment", "view")
    policy = InventoryReplenishmentPolicy
    balances = stock_balance_query(access, StockFilters(warehouse_id=warehouse_id)).subquery()
    stock = balances.c
    purchases = (
        open_supply_query(access.company_id, warehouse_id=warehouse_id)
        .cte("approved_purchase_supply")
        .prefix_with("MATERIALIZED", dialect="postgresql")
    )
    purchase = purchases.c
    arrival_end = literal(order_date, type_=Date()) + policy.lead_time_days
    supply = (
        select(
            func.coalesce(func.sum(purchase.quantity), 0).label("open_quantity"),
            func.coalesce(
                func.sum(purchase.quantity).filter(
                    purchase.expected_receipt_date.between(order_date, arrival_end),
                ),
                0,
            ).label("scheduled_quantity"),
            func.coalesce(
                func.sum(purchase.quantity).filter(
                    purchase.expected_receipt_date < order_date,
                ),
                0,
            ).label("overdue_quantity"),
        )
        .where(
            purchase.item_id == policy.item_id,
            purchase.warehouse_id == policy.warehouse_id,
            purchase.branch_id.is_not_distinct_from(policy.branch_id),
        )
        .correlate(policy)
        .lateral()
    )
    sql = (
        _policy_scope(access, warehouse_id)
        .outerjoin(
            balances,
            and_(
                stock.warehouse_id == policy.warehouse_id,
                stock.item_id == policy.item_id,
                stock.branch_id.is_not_distinct_from(policy.branch_id),
                stock.ownership == "owned",
            ),
        )
        .join(supply, true())
        .where(policy.enabled)
        .add_columns(
            func.coalesce(func.sum(stock.quantity).filter(stock.stock_state != "in_transit"), 0),
            func.coalesce(func.sum(stock.quantity).filter(stock.stock_state == "quarantined"), 0),
            func.coalesce(func.sum(stock.reserved_quantity), 0),
            func.coalesce(func.sum(stock.quantity).filter(stock.stock_state == "in_transit"), 0),
            supply.c.open_quantity,
            supply.c.scheduled_quantity,
            supply.c.overdue_quantity,
        )
        .group_by(
            policy.id,
            supply.c.open_quantity,
            supply.c.scheduled_quantity,
            supply.c.overdue_quantity,
        )
        .limit(limit)
        .offset(offset)
        .execution_options(populate_existing=True)
    )
    if policy_id is not None:
        sql = sql.where(policy.id == policy_id)
    if item_id is not None:
        sql = sql.where(policy.item_id == item_id)
    return tuple(
        _planning_row(
            rule,
            Decimal(on_hand),
            Decimal(quarantine),
            Decimal(reserved),
            Decimal(transit),
            Decimal(open_purchase),
            Decimal(scheduled),
            Decimal(overdue),
            order_date,
        )
        for rule, on_hand, quarantine, reserved, transit, open_purchase, scheduled, overdue
        in session.execute(sql)
    )


@dataclass(frozen=True, slots=True)
class TransferSuggestion:
    item_id: uuid.UUID
    branch_id: uuid.UUID | None
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    lot_id: uuid.UUID | None
    expires_on: date | None
    quantity: Decimal


@dataclass(slots=True)
class _TransferSupply:
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    lot_id: uuid.UUID | None
    expires_on: date | None
    quantity: Decimal


def transfer_preview(
    session: Session,
    access: CompanyAccess,
    *,
    item_id: uuid.UUID | None,
    order_date: date,
) -> tuple[TransferSuggestion, ...]:
    """Propose transfers from available stock above the source's minimum."""
    access.require("replenishment", "view")
    if item_id is None:
        scope = _policy_scope(access, None).subquery()
        item_ids = session.scalars(
            select(scope.c.item_id).distinct().order_by(scope.c.item_id)
        ).all()
        return tuple(
            suggestion for key in item_ids
            for suggestion in transfer_preview(session, access, item_id=key, order_date=order_date)
        )
    plan = planning(
        session,
        access,
        item_id=item_id,
        warehouse_id=None,
        order_date=order_date,
        limit=None,
        offset=0,
    )
    stock = stock_balance_query(access, StockFilters(item_id=item_id)).subquery()
    balance = stock.c
    lot = InventoryLot
    positions = session.execute(
        select(
            balance.warehouse_id,
            balance.branch_id,
            balance.lot_id,
            lot.expires_on,
            balance.sellable_quantity,
        )
        .outerjoin(lot, and_(lot.company_id == access.company_id, lot.id == balance.lot_id))
        .where(
            balance.sellable_quantity > 0,
            or_(lot.expires_on.is_(None), lot.expires_on >= order_date),
        )
        .order_by(
            balance.warehouse_id, balance.branch_id, lot.expires_on.nulls_last(), balance.lot_id
        )
    )
    supply = [_TransferSupply(*position) for position in positions]
    with localcontext(prec=50):
        budgets = {
            (row.policy.warehouse_id, row.policy.branch_id): max(
                Decimal(0), row.sellable_quantity - row.policy.minimum_quantity
            )
            for row in plan
        }
        proposals = []
        for row in plan:
            target = row.policy
            needed = row.proposed_quantity_after_transfers or Decimal(0)
            for source in supply:
                if needed <= 0:
                    break
                if (
                    source.branch_id != target.branch_id
                    or source.warehouse_id == target.warehouse_id
                ):
                    continue
                source_key = (source.warehouse_id, source.branch_id)
                amount = min(needed, source.quantity, budgets.get(source_key, Decimal(0)))
                if amount <= 0:
                    continue
                budgets[source_key] -= amount
                source.quantity -= amount
                needed -= amount
                proposals.append(
                    TransferSuggestion(
                        item_id,
                        target.branch_id,
                        source.warehouse_id,
                        target.warehouse_id,
                        source.lot_id,
                        source.expires_on,
                        amount,
                    )
                )
    return tuple(proposals)


def review_plan(
    session: Session,
    access: CompanyAccess,
    *,
    policy_id: uuid.UUID,
    order_date: date,
) -> PlanningRow:
    """Take the same stock lock as receipts, transfers and reservation changes."""
    access.require("replenishment", "view")
    policy = InventoryReplenishmentPolicy
    key = session.execute(
        _policy_scope(access, None)
        .where(policy.id == policy_id)
        .with_only_columns(policy.warehouse_id, policy.item_id)
    ).one_or_none()
    if key is None:
        raise NotFoundError("replenishment policy not found")
    warehouse_id, item_id = key
    lock_stock_items(session, access.company_id, warehouse_id, (item_id,))
    rows = planning(
        session,
        access,
        warehouse_id=warehouse_id,
        policy_id=policy_id,
        order_date=order_date,
        limit=1,
        offset=0,
    )
    if not rows:
        raise ConflictError("replenishment policy is no longer active", field_name="review_digest")
    return rows[0]
