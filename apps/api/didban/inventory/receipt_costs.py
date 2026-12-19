"""Allocate a reviewed purchase cost to its remaining stock and expense destinations."""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import TypedDict

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError
from didban.inventory.costing import update_layer_balance
from didban.inventory.ledger import lock_stock_items
from didban.ledger.journal_inputs import LineInput
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.receipt_evidence import posted_inventory_debits
from didban.persistence.inventory_ledger_models import (
    InventoryAdjustmentConsumption,
    InventoryCostLayer,
    InventoryLayerAdjustment,
    InventoryMovement,
)
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion


class _Expense(TypedDict):
    movement_id: str
    amount_irr: str
    basis_quantity: str


class _Effect(TypedDict):
    layer_id: str
    prior_cost_irr: str
    remaining_quantity: str
    remaining_share_irr: str
    amount_irr: str
    issues: list[_Expense]


@dataclass(frozen=True, slots=True)
class LayerCost:
    receipt_line_id: uuid.UUID
    debit: JournalLine
    effects: list[_Effect]
    expenses: dict[str, JournalLine]
    routed: bool

    def evidence(self) -> dict:
        root = self.effects[0]
        record = {
            "layer_id": root["layer_id"],
            "receipt_line_id": str(self.receipt_line_id),
            "receipt_journal_id": str(self.debit.journal_id),
            "receipt_version": self.debit.version,
            "receipt_position": self.debit.position,
            "amount_irr": str(sum(int(effect["amount_irr"]) for effect in self.effects)),
            "prior_cost_irr": root["prior_cost_irr"],
        }
        if self.routed:
            return {**record, "route": self.effects}
        if root["issues"]:
            record.update(
                remaining_quantity=root["remaining_quantity"],
                remaining_share_irr=root["remaining_share_irr"],
                issues=[self._legacy_issue(issue) for issue in root["issues"]],
            )
        return record

    def _legacy_issue(self, issue: _Expense) -> dict:
        debit = self.expenses[issue["movement_id"]]
        return {
            "movement_id": issue["movement_id"],
            "journal_id": str(debit.journal_id),
            "version": debit.version,
            "position": debit.position,
            "amount_irr": issue["amount_irr"],
        }


def apportioned(total: int, weights: list[Decimal]) -> list[int]:
    """Allocate signed rials using cumulative half-up rounding."""
    denominator = Fraction(sum(weights))
    cumulative = Fraction(0)
    previous = 0
    shares = []
    for weight in weights:
        cumulative += Fraction(weight)
        rounded = math.floor(total * cumulative / denominator + Fraction(1, 2))
        shares.append(rounded - previous)
        previous = rounded
    return shares


def _receipt_layers(
    session: Session,
    company: uuid.UUID,
    receipt_ids: set[uuid.UUID],
) -> dict[uuid.UUID, InventoryCostLayer]:
    layer, move = InventoryCostLayer, InventoryMovement
    return dict(
        session.execute(
            select(move.source_line_id, layer)
            .join_from(
                layer, move, and_(move.company_id == layer.company_id, move.id == layer.movement_id)
            )
            .where(
                layer.company_id == company,
                move.movement_kind == "purchase_receipt",
                move.source_line_id.in_(receipt_ids),
            )
        )
        .tuples()
        .all()
    )


def _stock_positions(
    session: Session,
    company: uuid.UUID,
    root_ids: set[uuid.UUID],
) -> set[tuple[uuid.UUID, uuid.UUID]]:
    layer = InventoryCostLayer
    return set(
        session.execute(
            select(layer.warehouse_id, layer.item_id).where(
                layer.company_id == company,
                or_(layer.id.in_(root_ids), layer.fifo_root_layer_id.in_(root_ids)),
            )
        )
        .tuples()
        .all()
    )


def lock_receipt_stock(
    session: Session,
    company: uuid.UUID,
    receipt_ids: set[uuid.UUID],
) -> dict[uuid.UUID, InventoryCostLayer]:
    roots = _receipt_layers(session, company, receipt_ids)
    if roots.keys() != receipt_ids:
        raise ConflictError("a posted purchase receipt layer is unavailable")
    root_ids = {layer.id for layer in roots.values()}
    positions = _stock_positions(session, company, root_ids)
    warehouses = defaultdict(set)
    for warehouse, item in positions:
        warehouses[warehouse].add(item)
    for warehouse, items in sorted(warehouses.items()):
        lock_stock_items(session, company, warehouse, items)
    if not _stock_positions(session, company, root_ids) <= positions:
        raise ConflictError("the purchase receipt stock moved during review", field_name="version")
    return roots


def _expense_debits(
    session: Session,
    company: uuid.UUID,
    movements: set[uuid.UUID],
) -> dict[str, JournalLine]:
    move, journal, version, line = InventoryMovement, Journal, JournalVersion, JournalLine
    original_account = case(
        (
            move.source_kind.in_(
                ("stocktake_shortage", "promotional_issue", "branch_transfer_loss")
            ),
            version.operation["expense_account_id"].astext,
        ),
        else_=version.operation["account_mappings"]["sales"]["cogs"]["account_id"].astext,
    )
    query = (
        select(move.id, line)
        .join_from(
            move,
            journal,
            and_(journal.company_id == move.company_id, journal.id == move.journal_id),
        )
        .join(
            version,
            and_(
                version.company_id == journal.company_id,
                version.journal_id == journal.id,
                version.version == journal.current_version,
            ),
        )
        .join(
            line,
            and_(
                line.company_id == version.company_id,
                line.journal_id == version.journal_id,
                line.version == version.version,
            ),
        )
        .where(
            move.company_id == company,
            move.id.in_(movements),
            journal.posted_at.is_not(None),
            line.side == "debit",
            line.is_replacement.is_(False),
            line.account_id == original_account.cast(line.account_id.type),
        )
        .order_by(line.position)
    )
    debits: dict[str, JournalLine] = {}
    for move_id, entry in session.execute(query):
        previous = debits.setdefault(str(move_id), entry)
        if LedgerLeg.from_line(previous) != LedgerLeg.from_line(entry):
            raise ConflictError("the original issue expense debit is ambiguous")
    if len(debits) != len(movements):
        raise ConflictError("the original issue expense debit is unavailable")
    return debits


@dataclass(frozen=True, slots=True)
class PendingPurchaseReturn:
    quantity: Decimal
    fifo_cost: Decimal
    layer_id: uuid.UUID | None = None


def plan(
    session: Session,
    access: CompanyAccess,
    *,
    day: date,
    branch_id: uuid.UUID | None,
    shares: Mapping[uuid.UUID, int],
    returned: PendingPurchaseReturn | None = None,
    linked: bool = False,
) -> tuple[LayerCost, ...]:
    shares = {key: value for key, value in shares.items() if value}
    if not shares:
        return ()
    company = access.company_id
    roots = lock_receipt_stock(session, company, set(shares))
    debits = posted_inventory_debits(session, company, set(shares))
    result = []
    for receipt_id, amount in shares.items():
        debit = debits.get(receipt_id)
        root = roots[receipt_id]
        if debit is None or root.branch_id != branch_id or root.received_on > day:
            raise ConflictError("the original inventory debit is unavailable")
        if not linked and (
            session.scalar(
                select(InventoryCostLayer.id)
                .where(
                    InventoryCostLayer.company_id == company,
                    InventoryCostLayer.fifo_root_layer_id == root.id,
                    InventoryCostLayer.accounting_movement_id.is_not(None),
                )
                .limit(1)
            )
            is not None
        ):
            raise ConflictError(
                "purchase cost adjustment after physical transit arrival "
                "requires a reviewed cost route",
                field_name="document_date",
            )
        # A single-branch purchase journal cannot update the clearing balance or
        # inventory accounts belonging to a different branch after dispatch.
        transferred = session.scalar(
            select(InventoryCostLayer.id)
            .join(
                InventoryMovement,
                and_(
                    InventoryMovement.company_id == InventoryCostLayer.company_id,
                    InventoryMovement.id == InventoryCostLayer.movement_id,
                ),
            )
            .where(
                InventoryCostLayer.company_id == company,
                InventoryCostLayer.fifo_root_layer_id == root.id,
                InventoryMovement.source_kind.in_(
                    ("branch_transfer_dispatch", "branch_transfer_receipt")
                ),
            )
            .limit(1)
        )
        if transferred is not None and not linked:
            raise ConflictError(
                "purchase cost adjustment after cross-branch dispatch "
                "requires linked branch journals",
                field_name="document_date",
            )
        effects = session.scalar(
            select(
                func.didban_purchase_cost_route(
                    company,
                    root.id,
                    day,
                    amount,
                    returned.quantity if returned else Decimal(0),
                    returned.fifo_cost if returned else Decimal(0),
                    (returned.layer_id or root.id) if returned else root.id,
                )
            )
        )
        if effects is None:
            raise ConflictError(
                "purchase cost cannot reconcile to the dated stock and expense evidence",
                field_name="document_date",
            )
        moves = {
            uuid.UUID(issue["movement_id"]) for effect in effects for issue in effect["issues"]
        }
        expenses = _expense_debits(session, company, moves) if moves else {}
        only = effects[0]
        direct_quantity = Decimal(only["remaining_quantity"]) + sum(
            Decimal(issue["basis_quantity"]) for issue in only["issues"]
        )
        routed = returned is not None or len(effects) > 1 or direct_quantity != root.quantity
        if not routed and moves:
            routed = (
                session.scalar(
                    select(func.count())
                    .select_from(InventoryMovement)
                    .where(
                        InventoryMovement.company_id == company,
                        InventoryMovement.id.in_(moves),
                        InventoryMovement.movement_kind != "sales_issue",
                    )
                )
                > 0
            )
        result.append(LayerCost(receipt_id, debit, effects, expenses, routed))
    return tuple(result)


def journal_lines(
    costs: tuple[LayerCost, ...],
    *,
    inventory_credit: tuple[LedgerLeg, int] | None = None,
) -> tuple[LineInput, ...]:
    by_leg = defaultdict(int)
    if inventory_credit is not None:
        leg, amount = inventory_credit
        by_leg[leg] -= amount
    for cost in costs:
        stock_leg = LedgerLeg.from_line(cost.debit)
        for effect in cost.effects:
            by_leg[stock_leg] += int(effect["remaining_share_irr"])
            for issue in effect["issues"]:
                by_leg[LedgerLeg.from_line(cost.expenses[issue["movement_id"]])] += int(
                    issue["amount_irr"]
                )
    return tuple(
        line
        for leg, amount in by_leg.items()
        for line in leg.whole_rial_lines(abs(amount), "debit" if amount > 0 else "credit")
    )


def apply(
    session: Session,
    access: CompanyAccess,
    source_kind: str,
    source_id: uuid.UUID,
    journal: Journal,
    day: date,
    costs: tuple[LayerCost, ...],
) -> None:
    posted_at = journal.posted_at
    if posted_at is None:
        raise ConflictError("post the journal before applying its purchase costs")
    for cost in costs:
        for effect in cost.effects:
            amount = Decimal(effect["amount_irr"])
            if not amount:
                continue
            remaining = Decimal(effect["remaining_share_irr"])
            layer_id = uuid.UUID(effect["layer_id"])
            adjustment_id = uuid.uuid4()
            capitalized_quantity = (
                Decimal(effect["remaining_quantity"])
                if remaining and (cost.routed or effect["issues"])
                else None
            )
            session.add(
                InventoryLayerAdjustment(
                    id=adjustment_id,
                    company_id=access.company_id,
                    layer_id=layer_id,
                    adjustment_kind="price_correction",
                    document_date=day,
                    amount_irr=amount,
                    remaining_share_irr=remaining,
                    consumed_share_irr=amount - remaining,
                    capitalized_quantity=capitalized_quantity,
                    journal_id=journal.id,
                    source_kind=source_kind,
                    source_document_id=source_id,
                    posted_by=access.actor.user_id,
                    posted_at=posted_at,
                )
            )
            session.flush()
            session.add_all(
                InventoryAdjustmentConsumption(
                    company_id=access.company_id,
                    adjustment_id=adjustment_id,
                    movement_id=uuid.UUID(issue["movement_id"]),
                    value_irr=Decimal(issue["amount_irr"]),
                    basis_quantity=Decimal(issue["basis_quantity"]) if cost.routed else None,
                )
                for issue in effect["issues"]
                if int(issue["amount_irr"])
            )
            if remaining:
                update_layer_balance(session, access.company_id, layer_id, remaining, posted_at)
    session.flush()
