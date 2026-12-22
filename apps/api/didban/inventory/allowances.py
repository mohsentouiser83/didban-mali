"""Review and post lower-of-cost-and-NRV adjustments beside the FIFO ledger."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from typing import TYPE_CHECKING, Literal

from sqlalchemy import case, func, or_, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.inventory import ledger, reports
from didban.ledger.journal_inputs import DraftInput, LineInput, digest, money
from didban.ledger.journal_references import branch_visible
from didban.persistence.inventory_ledger_models import InventoryValuationAllowance
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import ChartAccountRole
from didban.persistence.stage2_models import InventoryValuationAction
from didban.trade import documents, orders

if TYPE_CHECKING:
    from didban.ledger.journals import JournalRecord

WORKFLOW = "inventory_valuation"
_LIMIT = Decimal("1e24")


def managed(operation: dict | None) -> bool:
    return operation is not None and operation.get("workflow") == WORKFLOW


def _branch(
    session: Session,
    access: CompanyAccess,
    warehouse_id: uuid.UUID | None,
) -> uuid.UUID | None:
    if warehouse_id is None:
        if access.branch_scope != "all":
            raise PermissionDeniedError("company-wide valuation requires access to all branches")
        return None
    warehouse = documents.get_active_warehouse(session, access, warehouse_id)
    if not branch_visible(access, warehouse.branch_id):
        raise PermissionDeniedError("warehouse is outside your branch scope")
    return warehouse.branch_id


def _amount(value: Decimal, field: str, *, positive: bool = False) -> Decimal:
    if (
        not value.is_finite()
        or not 0 <= value < _LIMIT
        or value != value.to_integral_value()
        or (positive and value == 0)
    ):
        raise InvalidInputError("enter an exact whole-rial amount", field_name=field)
    return Decimal(int(value))


def create(
    session: Session,
    access: CompanyAccess,
    *,
    item_id: uuid.UUID,
    warehouse_id: uuid.UUID | None,
    action_kind: Literal["write_down", "reversal"],
    as_of: date,
    amount_irr: Decimal,
    net_realizable_value_irr: Decimal,
    evidence: dict,
) -> InventoryValuationAction:
    access = orders.lock_current_membership(session, access)
    access.require("stock_allowances", "create")
    branch_id = _branch(session, access, warehouse_id)
    master_data.require_reference(
        session,
        access,
        record_id=item_id,
        kind="item",
        field_name="item_id",
        branch_id=branch_id,
    )
    if not evidence:
        raise InvalidInputError("provide evidence of recoverable value", field_name="evidence")
    action = InventoryValuationAction(
        id=uuid.uuid4(),
        company_id=access.company_id,
        item_id=item_id,
        warehouse_id=warehouse_id,
        branch_id=branch_id,
        action_kind=action_kind,
        as_of=as_of,
        status="draft",
        version=1,
        amount_irr=_amount(amount_irr, "amount_irr", positive=True),
        net_realizable_value_irr=_amount(net_realizable_value_irr, "net_realizable_value_irr"),
        evidence=evidence,
        created_by=access.actor.user_id,
    )
    session.add(action)
    session.flush()
    return action


def list_actions(
    session: Session, access: CompanyAccess, limit: int, offset: int,
) -> list[InventoryValuationAction]:
    access.require("stock_allowances", "view")
    query = select(InventoryValuationAction).where(
        InventoryValuationAction.company_id == access.company_id,
    )
    if access.branch_scope != "all":
        query = query.where(InventoryValuationAction.branch_id.in_(access.branch_ids))
    return list(session.scalars(query.order_by(
        InventoryValuationAction.created_at.desc(), InventoryValuationAction.id,
    ).limit(limit).offset(offset)))


def get(
    session: Session,
    access: CompanyAccess,
    action_id: uuid.UUID,
    *,
    lock: bool = False,
) -> InventoryValuationAction:
    access.require("stock_allowances", "view")
    query = select(InventoryValuationAction).where(
        InventoryValuationAction.company_id == access.company_id,
        InventoryValuationAction.id == action_id,
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    action = session.scalar(query)
    if action is None or not branch_visible(access, action.branch_id):
        raise NotFoundError("inventory valuation action not found")
    return action


def _lock_stock(session: Session, action: InventoryValuationAction) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.inventory.valuation:{action.company_id}:{action.item_id}"},
    )
    warehouses = (
        [action.warehouse_id]
        if action.warehouse_id is not None
        else list(
            session.scalars(
                select(MasterDataRecord.id)
                .where(
                    MasterDataRecord.company_id == action.company_id,
                    MasterDataRecord.kind == "warehouse",
                )
                .order_by(MasterDataRecord.id)
            )
        )
    )
    for warehouse in warehouses:
        ledger.lock_stock_items(session, action.company_id, warehouse, (action.item_id,))


def _existing(
    session: Session,
    action: InventoryValuationAction,
) -> Decimal:
    row = InventoryValuationAllowance
    scope = (
        row.warehouse_id.is_not(None) if action.warehouse_id is None else row.warehouse_id.is_(None)
    )
    signed = case((row.allowance_kind == "reversal", -row.amount_irr), else_=row.amount_irr)
    filtered = (
        select(row.warehouse_id, func.sum(signed), func.max(row.as_of))
        .where(
            row.company_id == action.company_id,
            row.item_id == action.item_id,
            or_(row.warehouse_id.is_not_distinct_from(action.warehouse_id), scope),
        )
        .group_by(row.warehouse_id)
    )
    existing = Decimal(0)
    for warehouse_id, amount, latest in session.execute(filtered):
        if latest > action.as_of:
            raise ConflictError(
                "valuation date precedes a later posted allowance",
                field_name="as_of",
            )
        if warehouse_id == action.warehouse_id:
            existing = amount
        elif amount != 0:
            raise ConflictError("reverse the outstanding allowance in the overlapping stock scope")
    return existing


def _material(
    session: Session,
    access: CompanyAccess,
    action: InventoryValuationAction,
) -> tuple[DraftInput, dict[str, object]]:
    branch = _branch(session, access, action.warehouse_id)
    master_data.require_reference(
        session,
        access,
        record_id=action.item_id,
        kind="item",
        field_name="item_id",
        branch_id=branch,
    )
    events = reports.owned_stock_events(
        access,
        reports.StockFilters(
            item_id=action.item_id,
            warehouse_id=action.warehouse_id,
            branch_id=branch,
        ),
        action.as_of,
    ).c
    cost = session.scalar(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (events.direction == "out", -events.value_irr),
                        else_=events.value_irr,
                    )
                ),
                0,
            )
        )
    )
    existing = _existing(session, action)
    with localcontext(prec=50):
        target = max(cost - action.net_realizable_value_irr, Decimal(0))
        signed = target - existing
    expected = signed if action.action_kind == "write_down" else -signed
    if expected != action.amount_irr:
        raise InvalidInputError(
            "adjustment must reconcile cost, existing allowance and recoverable value",
            field_name="amount_irr",
        )
    roles = tuple(
        session.get(ChartAccountRole, (access.company_id, role))
        for role in ("inventory_writedown_expense", "inventory_writedown")
    )
    expense, allowance = roles
    if expense is None or allowance is None or expense.account_id == allowance.account_id:
        raise InvalidInputError(
            "map separate inventory allowance and expense accounts", field_name="account_mapping"
        )
    debit, credit = (
        (expense.account_id, allowance.account_id)
        if signed > 0
        else (allowance.account_id, expense.account_id)
    )
    amount = money(action.amount_irr)
    return DraftInput(
        action.as_of,
        branch,
        "تعدیل ذخیرهٔ کاهش ارزش موجودی",
        (LineInput(debit, "debit", amount, "rial"), LineInput(credit, "credit", amount, "rial")),
    ), {
        "workflow": WORKFLOW,
        "action_id": str(action.id),
        "action_version": action.version,
        "item_id": str(action.item_id),
        "warehouse_id": str(action.warehouse_id) if action.warehouse_id is not None else None,
        "kind": action.action_kind,
        "gross_irr": money(cost),
        "prior_allowance_irr": money(existing),
        "new_allowance_irr": money(target),
        "net_realizable_value_irr": money(action.net_realizable_value_irr),
        "evidence": action.evidence,
    }


def prepare(
    session: Session,
    access: CompanyAccess,
    action_id: uuid.UUID,
    *,
    version: int,
) -> JournalRecord:
    from didban.ledger import journals  # noqa: PLC0415

    access = orders.lock_current_membership(session, access)
    access.require("stock_allowances", "create")
    action = get(session, access, action_id, lock=True)
    if action.version != version:
        raise ConflictError("inventory valuation version changed", field_name="version")
    if action.status == "posted":
        return journals.journal_detail(session, access, action.journal_id)
    draft, operation = _material(session, access, action)
    if action.journal_id is not None:
        existing = journals.journal_detail(session, access, action.journal_id)
        if existing.revision.operation == operation:
            return existing
    result = journals.create_controlled_draft(
        session,
        access,
        request_key=f"system:inventory-valuation:{digest(operation)}",
        draft=draft,
        operation=operation,
    )
    action.branch_id, action.journal_id = draft.branch_id, result.id
    session.flush()
    return result


def before_post(
    session: Session,
    access: CompanyAccess,
    journal_id: uuid.UUID,
    operation: dict | None,
) -> InventoryValuationAction | None:
    if not managed(operation):
        return None
    access.require("stock_allowances", "approve")
    action = get(session, access, uuid.UUID(operation["action_id"]), lock=True)
    if action.journal_id != journal_id or action.status != "draft":
        raise ConflictError("prepare the current valuation action before posting")
    _lock_stock(session, action)
    return action


def apply_post(
    session: Session,
    access: CompanyAccess,
    record: JournalRecord,
    action: InventoryValuationAction | None,
) -> None:
    if action is None:
        return
    draft, material = _material(session, access, action)
    if (
        record.revision.operation != material
        or draft.branch_id != record.revision.branch_id
        or tuple((line.account_id, line.side) for line in draft.lines)
        != tuple((line.account_id, line.side) for line in record.lines)
    ):
        raise ConflictError("inventory valuation evidence changed", field_name="version")
    session.add(
        InventoryValuationAllowance(
            id=action.id,
            company_id=action.company_id,
            item_id=action.item_id,
            warehouse_id=action.warehouse_id,
            allowance_kind=action.action_kind,
            as_of=action.as_of,
            amount_irr=action.amount_irr,
            net_realizable_value_irr=action.net_realizable_value_irr,
            evidence=material,
            journal_id=record.id,
            posted_by=access.actor.user_id,
            posted_at=datetime.now(UTC),
        )
    )
    action.status = "posted"
    action.version += 1
    session.flush()
    record_audit(
        session,
        access,
        event="inventory.allowance_posted",
        detail={"id": str(action.id), "journal_id": str(record.id)},
    )
