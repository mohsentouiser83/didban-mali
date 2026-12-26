"""Approve immutable purchase orders and measure their undelivered commitments."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.budgets import purchases
from didban.company import service as company_settings
from didban.errors import ConflictError, InvalidInputError
from didban.inventory.ledger import current_profile, lock_stock_items
from didban.inventory.purchase_receipts import received_quantities_query
from didban.ledger.journal_inputs import digest, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.purchase_budget_models import (
    PurchaseBudget,
    PurchaseBudgetOrderDecision,
    PurchaseBudgetVersion,
)
from didban.persistence.trade_models import PurchaseOrderApproval, TradeOrder, TradeOrderLine
from didban.trade import documents, orders


@dataclass(frozen=True, slots=True)
class ApprovalInput:
    version: int
    digest: str
    warehouse_id: uuid.UUID
    expected_receipt_date: date
    exception_reason: str | None = None
    exception_budget_digest: str | None = None


@dataclass(frozen=True, slots=True)
class CommitmentLine:
    order_line_id: uuid.UUID
    item_id: uuid.UUID
    ordered_quantity: Decimal
    received_quantity: Decimal
    remaining_quantity: Decimal
    remaining_value_irr: Decimal


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    order_id: uuid.UUID
    version: int
    digest: str
    approval: PurchaseOrderApproval | None
    lines: tuple[CommitmentLine, ...]
    remaining_value_irr: Decimal
    budget_decision: PurchaseBudgetOrderDecision | None = None
    budget_decisions: tuple[PurchaseBudgetOrderDecision, ...] = ()
    budget_assessments: tuple[purchases.Assessment, ...] = ()
    exception_budget_digest: str | None = None


def _review_digest(order: TradeOrder) -> str:
    return digest((order.id, order.version, order.request_digest))


def _saved_decisions(
    session: Session, company_id: uuid.UUID, order_id: uuid.UUID,
) -> list[tuple[PurchaseBudgetOrderDecision, PurchaseBudget]]:
    decision, budget = PurchaseBudgetOrderDecision, PurchaseBudget
    return list(session.execute(
        select(decision, budget)
        .join(budget, and_(
            budget.company_id == decision.company_id, budget.id == decision.budget_id,
        ))
        .where(decision.company_id == company_id, decision.order_id == order_id)
        .order_by(budget.project_id.nulls_first(), budget.cost_center_id.nulls_first(), budget.id)
    ).tuples())


def _view(
    session: Session, access: CompanyAccess, order: TradeOrder, *, preview: bool = False,
) -> ApprovalRecord:
    line, approval = TradeOrderLine, PurchaseOrderApproval
    received = received_quantities_query(order.company_id).where(
        PurchaseReceiptLayer.order_id == order.id,
    ).subquery()
    rows = session.execute(
        select(line, func.coalesce(received.c.received_quantity, 0), approval)
        .outerjoin(received, received.c.order_line_id == line.id)
        .outerjoin(approval, and_(approval.company_id == line.company_id,
                                  approval.order_id == line.order_id))
        .where(
            line.company_id == order.company_id, line.order_id == order.id,
            line.asset_category_id.is_(None),
        )
        .order_by(line.position)
    ).all()
    lines = []
    with localcontext(prec=51):
        for line_item, received_quantity, _ in rows:
            remaining = line_item.quantity - received_quantity
            if remaining < 0:
                raise ConflictError("purchase receipts exceed the order quantity")
            lines.append(CommitmentLine(
                line_item.id, line_item.item_id, line_item.quantity, received_quantity,
                remaining, remaining * line_item.unit_price_irr,
            ))
        total = sum((line.remaining_value_irr for line in lines), Decimal(0))
    saved = rows[0][2] if rows else None
    decisions = ()
    assessments = ()
    exception_digest = None
    if access.can("budgets", "view"):
        can_view_dimensions = access.can("dimensions", "view")
        if saved is not None:
            recorded = _saved_decisions(session, order.company_id, order.id)
            decisions = tuple(
                decision for decision, budget in recorded
                if can_view_dimensions or not (budget.project_id or budget.cost_center_id)
            )
        elif preview:
            assessments = purchases.assess_order(
                session, order, purchases.order_period(session, order), total,
                include_dimensions=can_view_dimensions,
            )
            overruns = [review for review in assessments if review.exceeds_limit]
            if access.can("budgets", "approve") and all(
                review.overrun_policy == "allow_exception" for review in overruns
            ):
                exception_digest = purchases.exception_digest([
                    (review.budget_id, review.version_digest) for review in overruns
                ])
    return ApprovalRecord(
        order.id, order.version, _review_digest(order), saved,
        tuple(lines), total, decisions[0] if decisions else None, decisions,
        assessments, exception_digest,
    )


def get(session: Session, access: CompanyAccess, order_id: uuid.UUID) -> ApprovalRecord:
    order = orders.get_order(session, access, kind="purchase", order_id=order_id)
    return _view(session, access, order, preview=True)


def _check_approval_retry(
    session: Session,
    access: CompanyAccess,
    saved: PurchaseOrderApproval,
    value: ApprovalInput,
    exception_reason: str | None,
) -> None:
    if (saved.warehouse_id, saved.expected_receipt_date) != (
        value.warehouse_id, value.expected_receipt_date,
    ):
        raise ConflictError("purchase order already has an approved delivery schedule")
    exceptions = [
        (decision, budget)
        for decision, budget in _saved_decisions(session, access.company_id, saved.order_id)
        if decision.exception_reason is not None
    ]
    reasons = {decision.exception_reason for decision, _ in exceptions}
    if reasons != ({exception_reason} if exception_reason is not None else set()):
        raise ConflictError("purchase order already has an approved budget decision")
    if exceptions:
        access.require("budgets", "approve")
        if any(budget.project_id or budget.cost_center_id for _, budget in exceptions):
            access.require("dimensions", "view")
        versions = []
        for decision, _ in exceptions:
            version = session.get(PurchaseBudgetVersion, (
                access.company_id, decision.budget_id, decision.budget_version,
            ))
            versions.append((decision.budget_id, version.digest))
        if purchases.exception_digest(versions) != value.exception_budget_digest:
            raise ConflictError(
                "approved purchase budget changed", field_name="exception_budget_digest",
            )


def approve(
    session: Session, access: CompanyAccess, *, order_id: uuid.UUID, value: ApprovalInput,
) -> ApprovalRecord:
    access = orders.lock_current_membership(session, access)
    access.require("purchase_orders", "approve")
    access.require("warehouses", "view")
    order = orders.get_order(session, access, kind="purchase", order_id=order_id)
    if order.is_service:
        raise InvalidInputError("service invoices use their own posting review")
    documents.lock_order_documents(session, access.company_id, order.id)
    if order.version != value.version or _review_digest(order) != value.digest:
        raise ConflictError("purchase order review version changed", field_name="version")
    exception_reason = value.exception_reason
    if exception_reason is not None:
        exception_reason = required_text(exception_reason, "exception_reason")
    if (exception_reason is None) != (value.exception_budget_digest is None):
        raise InvalidInputError(
            "provide both a reason and the approved budget digest",
            field_name="exception_budget_digest",
        )
    saved = orders.purchase_approval(session, order)
    if saved is not None:
        _check_approval_retry(session, access, saved, value, exception_reason)
        return _view(session, access, order)

    if value.expected_receipt_date < order.order_date:
        raise InvalidInputError(
            "expected receipt cannot precede the order date", field_name="expected_receipt_date"
        )
    warehouse = documents.get_active_warehouse(session, access, value.warehouse_id)
    if warehouse.branch_id is not None and warehouse.branch_id != order.branch_id:
        raise InvalidInputError("select a warehouse in the order branch", field_name="warehouse_id")
    require_branch(session, access, order.branch_id, lock=True)
    period = purchases.lock_order_scope(session, order)
    review = _view(session, access, order)
    lines = review.lines
    if not lines:
        raise InvalidInputError("asset purchases require no stock delivery", field_name="order_id")
    lock_stock_items(session, access.company_id, warehouse.id, (line.item_id for line in lines))
    for index, line in enumerate(lines):
        scale = current_profile(session, access.company_id, line.item_id).quantity_scale
        if line.remaining_quantity.quantize(Decimal(1).scaleb(-scale)) != line.remaining_quantity:
            raise InvalidInputError(
                "remaining quantity exceeds the item's current unit precision",
                field_name=f"lines.{index}.quantity",
            )
    decisions = purchases.decide_order(
        session, access, order, period, commitment_irr=review.remaining_value_irr,
        exception_reason=exception_reason,
        exception_budget_digest=value.exception_budget_digest,
    )
    company_settings.issue_document_number(
        session, access, "purchase_order", order.id, order.order_date
    )
    session.add(PurchaseOrderApproval(
        company_id=access.company_id, order_id=order.id, order_version=order.version,
        order_digest=value.digest, warehouse_id=warehouse.id,
        expected_receipt_date=value.expected_receipt_date, approved_by=access.actor.user_id,
    ))
    record_audit(session, access, event="purchase_order.approved", detail={
        "order_id": str(order.id), "version": order.version, "digest": value.digest,
        "warehouse_id": str(warehouse.id),
        "expected_receipt_date": value.expected_receipt_date.isoformat(),
    })
    session.flush()
    if decisions:
        session.add_all(decisions)
        session.flush()
    return _view(session, access, order)


def open_supply_query(
    company_id: uuid.UUID, *, warehouse_id: uuid.UUID | None,
) -> Select[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None, date, Decimal]]:
    """Take the open quantity per approved line after all posted receipts for that line."""
    approval, order, line = PurchaseOrderApproval, TradeOrder, TradeOrderLine
    received = received_quantities_query(company_id).subquery()
    remaining = line.quantity - func.coalesce(received.c.received_quantity, 0)
    query = (
        select(line.item_id, approval.warehouse_id, order.branch_id,
               approval.expected_receipt_date, remaining.label("quantity"))
        .select_from(approval)
        .join(order, and_(order.company_id == approval.company_id, order.id == approval.order_id))
        .join(line, and_(line.company_id == order.company_id, line.order_id == order.id))
        .outerjoin(received, received.c.order_line_id == line.id)
        .where(approval.company_id == company_id, remaining > 0, line.asset_category_id.is_(None))
    )
    if warehouse_id is not None:
        query = query.where(approval.warehouse_id == warehouse_id)
    return query
