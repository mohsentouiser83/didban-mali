"""Prepare and post an approved FIFO-valued stocktake shortage expense."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import cast

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory import stocktakes
from didban.inventory.ledger import (
    LayerConsumption,
    StockPosition,
    StockSource,
    plan_outbound,
    post_outbound,
)
from didban.inventory.reservations import unreserved_quantity
from didban.ledger import journals
from didban.ledger.journal_inputs import DraftInput, money
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.landed_cost_evidence import landed_cost_evidence, posted_landed_cost_debits
from didban.ledger.receipt_evidence import posted_inventory_debits
from didban.persistence.inventory_ledger_models import (
    InventoryCostLayer,
    InventoryLayerConsumption,
    InventoryMovement,
)
from didban.persistence.journal_models import JournalLine
from didban.persistence.models import ChartAccount
from didban.persistence.stage2_models import InventoryStocktake, InventoryStocktakeLine
from didban.trade.orders import lock_current_membership

_SOURCE = "stocktake_shortage"


@dataclass(frozen=True, slots=True)
class ExpenseInput:
    expense_account_id: uuid.UUID
    expense_detail1_id: uuid.UUID | None
    expense_detail2_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class _Issue:
    line: InventoryStocktakeLine
    position: StockPosition
    layers: tuple[LayerConsumption, ...]

    @property
    def value_irr(self) -> int:
        return sum(int(layer.value_irr) for layer in self.layers)


@dataclass(frozen=True, slots=True)
class _Plan:
    draft: DraftInput
    evidence: dict[str, object]
    issues: tuple[_Issue, ...]
    expense_version: int


def _original_debits(
    session: Session, company_id: uuid.UUID, layer_ids: set[uuid.UUID]
) -> dict[uuid.UUID, list[JournalLine]]:
    """Follow transfers and stock-state changes back to their original receipt debits."""
    layer, move, used = InventoryCostLayer, InventoryMovement, InventoryLayerConsumption
    columns = (
        layer.origin_layer_id,
        move.counterpart_movement_id,
        move.movement_kind,
        move.source_line_id,
        move.journal_id,
    )
    layer_movement = and_(move.company_id == layer.company_id, move.id == layer.movement_id)
    ancestry = (
        select(layer.id.label("issue_layer_id"), *columns)
        .join_from(layer, move, layer_movement)
        .where(layer.company_id == company_id, layer.id.in_(layer_ids))
        .cte(recursive=True)
    )
    current = ancestry.c
    previous = (
        select(current.issue_layer_id, *columns)
        .select_from(ancestry)
        .outerjoin(
            used,
            and_(
                used.company_id == company_id,
                used.movement_id == current.counterpart_movement_id,
                current.origin_layer_id.is_(None),
            ),
        )
        .join(
            layer,
            and_(
                layer.company_id == company_id,
                layer.id == func.coalesce(current.origin_layer_id, used.layer_id),
            ),
        )
        .join(move, layer_movement)
    )
    root = ancestry.union(previous).c
    roots = session.execute(
        select(root.issue_layer_id, root.movement_kind, root.source_line_id, root.journal_id)
        .where(root.origin_layer_id.is_(None), root.counterpart_movement_id.is_(None))
        .order_by(root.issue_layer_id, root.source_line_id)
    ).all()
    receipts = posted_inventory_debits(
        session,
        company_id,
        {
            row.source_line_id for row in roots
            if row.movement_kind in {"purchase_receipt", "opening"}
        },
        include_opening=True,
    )
    debits: dict[uuid.UUID, list[JournalLine]] = defaultdict(list)
    for issue_layer_id, movement_kind, line_id, journal_id in roots:
        debit = receipts.get(line_id) if movement_kind in {"purchase_receipt", "opening"} else None
        if debit is None or debit.journal_id != journal_id:
            raise ConflictError(
                "original inventory debit evidence is unavailable", field_name="lines"
            )
        debits[issue_layer_id].append(debit)
    if debits.keys() != layer_ids:
        raise ConflictError("original inventory debit evidence is incomplete", field_name="lines")
    return debits


def _expense_account(
    session: Session, access: CompanyAccess, account_id: uuid.UUID
) -> ChartAccount:
    account = session.scalar(
        select(ChartAccount)
        .where(ChartAccount.company_id == access.company_id, ChartAccount.id == account_id)
        .execution_options(populate_existing=True)
    )
    if (
        account is None
        or not account.is_active
        or account.level != "subsidiary"
        or not account.code.startswith(("7", "8"))
        or account.normal_balance not in ("debit", "either")
    ):
        raise InvalidInputError(
            "select an active expense account", field_name="expense_account_id"
        )
    return account


def _position(header: InventoryStocktake, line: InventoryStocktakeLine) -> StockPosition:
    return StockPosition(
        line.item_id,
        header.warehouse_id,
        header.branch_id,
        line.lot_id,
        cast(stocktakes.CountState, line.stock_state),
    )


def _add_landed_credit(
    layer: LayerConsumption,
    landed_debits: dict[uuid.UUID, JournalLine],
    expense_account_id: uuid.UUID,
    credits: dict[LedgerLeg, int],
    allocation: dict[str, object],
) -> None:
    share = layer.landed_cost
    if share is None:
        return
    debit = landed_debits.get(share.adjustment_id)
    if debit is None or debit.journal_id != share.journal_id:
        raise ConflictError("posted landed cost debit evidence is unavailable", field_name="lines")
    if debit.account_id == expense_account_id:
        raise InvalidInputError(
            "select an expense account distinct from inventory", field_name="expense_account_id"
        )
    credits[LedgerLeg.from_line(debit)] += int(share.value_irr)
    allocation["landed_cost"] = landed_cost_evidence(share, debit)


def _plan(
    session: Session,
    access: CompanyAccess,
    record: stocktakes.CountRecord,
    expense: ExpenseInput,
) -> _Plan:
    header = record.stocktake
    if record.status != "draft":
        raise ConflictError("only a draft stocktake can be adjusted", field_name="count_version")
    stocktakes.check_current_count(session, access, record)
    selected = []
    for line in record.lines:
        if line.difference_quantity > 0:
            raise ConflictError(
                "a stocktake with a surplus requires reviewed surplus valuation",
                field_name=f"lines.{line.position - 1}.counted_quantity",
            )
        if line.difference_quantity < 0:
            position = _position(header, line)
            if position.stock_state == "available" and -line.difference_quantity > (
                unreserved_quantity(session, access.company_id, position)
            ):
                raise ConflictError(
                    "release affected reservations before adjusting a shortage",
                    field_name=f"lines.{line.position - 1}.counted_quantity",
                )
            selected.append((line, position))
    if not selected:
        raise ConflictError("the stocktake has no shortage to adjust")
    planned_layers = plan_outbound(
        session,
        company_id=access.company_id,
        document_date=header.count_date,
        lines=tuple((position, -line.difference_quantity) for line, position in selected),
    )
    issues = tuple(
        _Issue(line, position, layers)
        for (line, position), layers in zip(selected, planned_layers, strict=True)
    )
    amount = sum(issue.value_irr for issue in issues)
    if amount == 0:
        raise ConflictError("quantity-only shortages have no journal amount", field_name="lines")
    debits = _original_debits(
        session, access.company_id, {layer.layer_id for issue in issues for layer in issue.layers}
    )
    landed_debits = posted_landed_cost_debits(
        session,
        access.company_id,
        {layer.landed_cost.adjustment_id for issue in issues for layer in issue.layers
         if layer.landed_cost is not None},
    )
    account = _expense_account(session, access, expense.expense_account_id)
    expense_leg = LedgerLeg(account.id, expense.expense_detail1_id, expense.expense_detail2_id)
    credits: dict[LedgerLeg, int] = defaultdict(int)
    shortages = []
    for issue in issues:
        allocations = []
        for layer in issue.layers:
            source = debits[layer.layer_id]
            legs = {LedgerLeg.from_line(entry) for entry in source}
            if len(legs) != 1:
                raise ConflictError(
                    "historical inventory accounts are ambiguous", field_name="lines"
                )
            (leg,) = legs
            if leg.account_id == account.id:
                raise InvalidInputError(
                    "select an expense account distinct from inventory",
                    field_name="expense_account_id",
                )
            credits[leg] += int(layer.receipt_value_irr)
            allocation: dict[str, object] = {
                "layer_id": str(layer.layer_id),
                "quantity": money(layer.quantity),
                "value_irr": money(layer.value_irr),
                "inventory_account_id": str(leg.account_id),
                "receipt_debits": [
                    {
                        "journal_id": str(entry.journal_id),
                        "version": entry.version,
                        "entry_position": entry.position,
                    }
                    for entry in source
                ],
            }
            _add_landed_credit(layer, landed_debits, account.id, credits, allocation)
            allocations.append(allocation)
        shortages.append(
            {
                "line_id": str(issue.line.id),
                "position": issue.line.position,
                "quantity": money(-issue.line.difference_quantity),
                "value_irr": str(issue.value_irr),
                "reason": issue.line.reason,
                "layers": allocations,
            }
        )
    lines = expense_leg.whole_rial_lines(amount, "debit")
    for leg, value in credits.items():
        lines.extend(leg.whole_rial_lines(value, "credit"))
    operation = {
        "stocktake_id": str(header.id),
        "count_version": header.version,
        "expense_account_id": str(account.id),
        "expense_account_version": account.version,
        "expense_detail1_id": str(expense.expense_detail1_id)
        if expense.expense_detail1_id
        else None,
        "expense_detail2_id": str(expense.expense_detail2_id)
        if expense.expense_detail2_id
        else None,
        "value_irr": str(amount),
        "shortages": shortages,
    }
    return _Plan(
        DraftInput(
            header.count_date,
            header.branch_id,
            f"کسری انبارگردانی {header.reference}",
            tuple(lines),
        ),
        operation,
        issues,
        account.version,
    )


def detail(
    session: Session, access: CompanyAccess, stocktake_id: uuid.UUID
) -> journals.JournalRecord:
    stocktakes.get(session, access, stocktake_id)
    journal = journals.stocktake_detail(session, access, stocktake_id)
    if journal is None:
        raise NotFoundError("stocktake journal draft not found")
    return journal


def prepare(
    session: Session,
    access: CompanyAccess,
    *,
    stocktake_id: uuid.UUID,
    count_version: int,
    journal_version: int | None,
    expense: ExpenseInput,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("inventory", "create")
    record = stocktakes.lock_count(session, access, stocktake_id)
    if record.stocktake.version != count_version:
        raise ConflictError("stocktake version changed", field_name="count_version")
    plan = _plan(session, access, record, expense)
    return journals.prepare_stocktake_shortage(
        session,
        access,
        stocktake_id=stocktake_id,
        expected_version=journal_version,
        draft=plan.draft,
        operation=plan.evidence,
    )


def post(
    session: Session,
    access: CompanyAccess,
    *,
    stocktake_id: uuid.UUID,
    count_version: int,
    version: int,
    approved_digest: str,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("inventory", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    record = stocktakes.lock_count(session, access, stocktake_id)
    journal = journals.stocktake_detail(session, access, stocktake_id)
    if journal is None:
        raise NotFoundError("stocktake journal draft not found")
    if journal.version != version or journal.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    operation = journal.revision.operation or {}
    if operation.get("count_version") != count_version:
        raise ConflictError("stocktake version changed", field_name="count_version")
    if journal.journal.posted_at is not None:
        return journal
    header = record.stocktake
    if header.version != count_version:
        raise ConflictError("stocktake version changed", field_name="count_version")
    expense = ExpenseInput(
        uuid.UUID(operation["expense_account_id"]),
        uuid.UUID(operation["expense_detail1_id"]) if operation["expense_detail1_id"] else None,
        uuid.UUID(operation["expense_detail2_id"]) if operation["expense_detail2_id"] else None,
    )
    plan = _plan(session, access, record, expense)
    if plan.evidence != operation:
        raise ConflictError(
            "stocktake valuation or account evidence changed", field_name="version"
        )
    posted = journals.post(
        session,
        access,
        journal_id=journal.id,
        version=version,
        approved_digest=approved_digest,
        stocktake_id=header.id,
    )
    if (
        _expense_account(session, access, expense.expense_account_id).version
        != plan.expense_version
    ):
        raise ConflictError("shortage expense account changed", field_name="version")
    for issue in plan.issues:
        movement = post_outbound(
            session,
            company_id=access.company_id,
            kind="adjustment_out",
            position=issue.position,
            source=StockSource(
                _SOURCE,
                header.id,
                issue.line.id,
                header.count_date,
                posted.id,
                access.actor.user_id,
            ),
            quantity=-issue.line.difference_quantity,
        )
        if movement.consumptions != issue.layers or movement.value_irr != issue.value_irr:
            raise ConflictError("stocktake FIFO evidence changed", field_name="version")
    header.status = "adjusted"
    header.version += 1
    header.posted_by = posted.journal.posted_by
    header.posted_at = posted.journal.posted_at
    record_audit(
        session,
        access,
        event="inventory.stocktake_shortage_posted",
        detail={"id": str(header.id), "journal_id": str(posted.id)},
    )
    session.flush()
    return posted
