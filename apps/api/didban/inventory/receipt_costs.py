"""Allocate reviewed purchase price changes between FIFO stock and prior issues."""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError
from didban.inventory.costing import base_cost_corrections, update_layer_balance
from didban.inventory.ledger import lock_stock_items
from didban.ledger.journal_inputs import LineInput, money
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.receipt_evidence import posted_inventory_debits
from didban.persistence.inventory_ledger_models import (
    InventoryAdjustmentConsumption,
    InventoryCostLayer,
    InventoryLayerAdjustment,
    InventoryLayerConsumption,
    InventoryMovement,
)
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion


@dataclass(frozen=True, slots=True)
class IssueCost:
    movement_id: uuid.UUID
    journal_id: uuid.UUID
    version: int
    position: int
    leg: LedgerLeg
    amount: int

    def evidence(self) -> dict:
        return {
            "movement_id": str(self.movement_id),
            "journal_id": str(self.journal_id),
            "version": self.version,
            "position": self.position,
            "amount_irr": str(self.amount),
        }


@dataclass(frozen=True, slots=True)
class LayerCost:
    layer_id: uuid.UUID
    receipt_line_id: uuid.UUID
    receipt_journal_id: uuid.UUID
    receipt_version: int
    receipt_position: int
    cost: Decimal
    leg: LedgerLeg
    amount: int
    remaining_quantity: Decimal
    remaining: int
    issues: tuple[IssueCost, ...]

    def evidence(self) -> dict:
        return {
            "layer_id": str(self.layer_id),
            "receipt_line_id": str(self.receipt_line_id),
            "receipt_journal_id": str(self.receipt_journal_id),
            "receipt_version": self.receipt_version,
            "receipt_position": self.receipt_position,
            "amount_irr": str(self.amount),
            "prior_cost_irr": money(self.cost),
            **(
                {
                    "remaining_quantity": money(self.remaining_quantity),
                    "remaining_share_irr": str(self.remaining),
                    "issues": [issue.evidence() for issue in self.issues],
                }
                if self.issues
                else {}
            ),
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


def _issue_debits(
    session: Session,
    company_id: uuid.UUID,
    movements: list[InventoryMovement],
) -> dict[uuid.UUID, JournalLine]:
    journal_ids = {move.journal_id for move in movements}
    if not journal_ids:
        return {}
    journal, version, line = Journal, JournalVersion, JournalLine
    query = (
        select(line)
        .join_from(
            line,
            journal,
            and_(
                journal.company_id == line.company_id,
                journal.id == line.journal_id,
                journal.current_version == line.version,
            ),
        )
        .join(
            version,
            and_(
                version.company_id == line.company_id,
                version.journal_id == line.journal_id,
                version.version == line.version,
            ),
        )
        .where(
            journal.company_id == company_id,
            journal.id.in_(journal_ids),
            journal.posted_at.is_not(None),
            line.side == "debit",
            line.is_replacement.is_(False),
            line.account_id
            == version.operation["account_mappings"]["sales"]["cogs"]["account_id"].astext.cast(
                line.account_id.type
            ),
        )
        .order_by(line.position)
    )
    debits: dict[uuid.UUID, JournalLine] = {}
    for entry in session.scalars(query):
        previous = debits.setdefault(entry.journal_id, entry)
        if LedgerLeg.from_line(previous) != LedgerLeg.from_line(entry):
            raise ConflictError("the original cost of sales debit is ambiguous")
    return debits


def _prior_issues(
    session: Session, company: uuid.UUID, layer_ids: set[uuid.UUID], day: date,
) -> dict[uuid.UUID, list[tuple[InventoryLayerConsumption, InventoryMovement]]]:
    layer, move, use = InventoryCostLayer, InventoryMovement, InventoryLayerConsumption
    usage: dict[uuid.UUID, list[tuple[InventoryLayerConsumption, InventoryMovement]]] = defaultdict(
        list
    )
    for consumption, issue in session.execute(
        select(use, move)
        .join_from(use, move, and_(move.company_id == use.company_id, move.id == use.movement_id))
        .where(use.company_id == company, use.layer_id.in_(layer_ids))
        .order_by(move.posting_sequence, move.id)
    ):
        if issue.document_date > day:
            raise ConflictError(
                "purchase cost precedes a later stock issue", field_name="document_date"
            )
        if issue.movement_kind != "sales_issue":
            raise ConflictError("purchase cost requires a receipt with traceable sales issues")
        usage[consumption.layer_id].append((consumption, issue))
    if (
        session.scalar(
            select(layer.id)
            .where(
                layer.company_id == company,
                layer.fifo_root_layer_id.in_(layer_ids),
            )
            .limit(1)
        )
        is not None
    ):
        raise ConflictError(
            "purchase cost cannot be split after the receipt stock has moved or returned"
        )
    adjustment = InventoryLayerAdjustment
    if (
        session.scalar(
            select(adjustment.id)
            .where(
                adjustment.company_id == company,
                adjustment.layer_id.in_(layer_ids),
                adjustment.document_date > day,
            )
            .limit(1)
        )
        is not None
    ):
        raise ConflictError(
            "purchase cost precedes a later layer adjustment", field_name="document_date"
        )

    return usage


def plan(
    session: Session,
    access: CompanyAccess,
    *,
    day: date,
    branch_id: uuid.UUID | None,
    shares: Mapping[uuid.UUID, int],
) -> tuple[LayerCost, ...]:
    shares = {key: value for key, value in shares.items() if value}
    if not shares:
        return ()
    company = access.company_id
    layer, move = InventoryCostLayer, InventoryMovement
    sources = session.execute(
        select(move.source_line_id, layer)
        .join_from(
            layer, move, and_(move.company_id == layer.company_id, move.id == layer.movement_id)
        )
        .where(
            layer.company_id == company,
            move.movement_kind == "purchase_receipt",
            move.source_line_id.in_(shares),
            move.document_date <= day,
            layer.branch_id.is_not_distinct_from(branch_id),
        )
    ).all()
    if len(sources) != len(shares):
        raise ConflictError("a posted purchase receipt layer is unavailable")
    warehouses = defaultdict(set)
    for _, stock in sources:
        warehouses[stock.warehouse_id].add(stock.item_id)
    for warehouse, items in sorted(warehouses.items()):
        lock_stock_items(session, company, warehouse, items)
    layer_ids = {stock.id for _, stock in sources}
    usage = _prior_issues(session, company, layer_ids, day)
    debits = posted_inventory_debits(session, company, set(shares))
    expenses = _issue_debits(
        session, company, [issue for used in usage.values() for _, issue in used]
    )
    corrections = base_cost_corrections(session, company, layer_ids)
    result = []
    stocks = dict(sources)
    for receipt_line_id, amount in shares.items():
        stock = stocks[receipt_line_id]
        debit = debits.get(receipt_line_id)
        if debit is None:
            raise ConflictError("the original inventory debit is unavailable")
        rows = usage[stock.id]
        remaining_quantity = stock.quantity - sum(row.quantity for row, _ in rows)
        *consumed, remaining = apportioned(
            amount,
            [row.quantity for row, _ in rows]
            + [
                remaining_quantity,
            ],
        )
        issues = []
        for (_, movement), value in zip(rows, consumed, strict=True):
            issue_debit = expenses.get(movement.journal_id)
            if issue_debit is None:
                raise ConflictError("the original cost of sales debit is unavailable")
            issues.append(
                IssueCost(
                    movement.id,
                    issue_debit.journal_id,
                    issue_debit.version,
                    issue_debit.position,
                    LedgerLeg.from_line(issue_debit),
                    value,
                )
            )
        capitalized, correction_total = corrections.get(stock.id, (Decimal(0), Decimal(0)))
        cost = stock.value_irr + capitalized
        if amount < 0 and (
            stock.value_irr + correction_total + amount <= 0
            or (remaining_quantity and cost - sum(row.value_irr for row, _ in rows) + remaining < 0)
        ):
            raise InvalidInputError(
                "adjusted layer cost must stay positive", field_name="amount_irr"
            )
        result.append(
            LayerCost(
                stock.id,
                receipt_line_id,
                debit.journal_id,
                debit.version,
                debit.position,
                cost,
                LedgerLeg.from_line(debit),
                amount,
                remaining_quantity,
                remaining,
                tuple(issues),
            )
        )
    return tuple(result)


def journal_lines(costs: tuple[LayerCost, ...]) -> tuple[LineInput, ...]:
    by_leg = defaultdict(int)
    for cost in costs:
        by_leg[cost.leg] += cost.remaining
        for issue in cost.issues:
            by_leg[issue.leg] += issue.amount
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
        adjustment_id = uuid.uuid4()
        session.add(
            InventoryLayerAdjustment(
                id=adjustment_id,
                company_id=access.company_id,
                layer_id=cost.layer_id,
                adjustment_kind="price_correction",
                document_date=day,
                amount_irr=Decimal(cost.amount),
                remaining_share_irr=Decimal(cost.remaining),
                consumed_share_irr=Decimal(cost.amount - cost.remaining),
                capitalized_quantity=cost.remaining_quantity
                if cost.issues and cost.remaining
                else None,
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
                movement_id=issue.movement_id,
                value_irr=Decimal(issue.amount),
            )
            for issue in cost.issues
            if issue.amount
        )
        if cost.remaining:
            update_layer_balance(
                session,
                access.company_id,
                cost.layer_id,
                Decimal(cost.remaining),
                posted_at,
            )
    session.flush()
