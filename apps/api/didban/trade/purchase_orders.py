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
from didban.errors import ConflictError, InvalidInputError
from didban.inventory.ledger import current_profile, lock_stock_items
from didban.inventory.purchase_receipts import received_quantities_query
from didban.ledger.journal_inputs import digest, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.purchase_budget_models import (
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


def _review_digest(order: TradeOrder) -> str:
    return digest((order.id, order.version, order.request_digest))


def _view(session: Session, access: CompanyAccess, order: TradeOrder) -> ApprovalRecord:
    line, approval = TradeOrderLine, PurchaseOrderApproval
    received = received_quantities_query(order.company_id).where(
        PurchaseReceiptLayer.order_id == order.id,
    ).subquery()
    rows = session.execute(
        select(line, func.coalesce(received.c.received_quantity, 0), approval)
        .outerjoin(received, received.c.order_line_id == line.id)
        .outerjoin(approval, and_(approval.company_id == line.company_id,
                                  approval.order_id == line.order_id))
        .where(line.company_id == order.company_id, line.order_id == order.id)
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
    decision = None
    if access.can("budgets", "view"):
        decision = session.get(PurchaseBudgetOrderDecision, (order.company_id, order.id))
    return ApprovalRecord(
        order.id, order.version, _review_digest(order), rows[0][2] if rows else None,
        tuple(lines), total, decision,
    )


def get(session: Session, access: CompanyAccess, order_id: uuid.UUID) -> ApprovalRecord:
    order = orders.get_order(session, access, kind="purchase", order_id=order_id)
    return _view(session, access, order)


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
    decision = session.get(PurchaseBudgetOrderDecision, (access.company_id, saved.order_id))
    saved_reason = decision.exception_reason if decision else None
    if saved_reason != exception_reason:
        raise ConflictError("purchase order already has an approved budget decision")
    if saved_reason is not None:
        access.require("budgets", "approve")
        version = session.get(PurchaseBudgetVersion, (
            access.company_id, decision.budget_id, decision.budget_version,
        ))
        if version.digest != value.exception_budget_digest:
            raise ConflictError(
                "approved purchase budget changed", field_name="exception_budget_digest",
            )


def approve(
    session: Session, access: CompanyAccess, *, order_id: uuid.UUID, value: ApprovalInput,
) -> ApprovalRecord:
    access = orders.lock_current_membership(session, access)
    access.require("purchasing", "approve")
    access.require("warehouses", "view")
    order = orders.get_order(session, access, kind="purchase", order_id=order_id)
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
    lock_stock_items(session, access.company_id, warehouse.id, (line.item_id for line in lines))
    for index, line in enumerate(lines):
        scale = current_profile(session, access.company_id, line.item_id).quantity_scale
        if line.remaining_quantity.quantize(Decimal(1).scaleb(-scale)) != line.remaining_quantity:
            raise InvalidInputError(
                "remaining quantity exceeds the item's current unit precision",
                field_name=f"lines.{index}.quantity",
            )
    decision = purchases.decide_order(
        session, access, order, period, commitment_irr=review.remaining_value_irr,
        exception_reason=exception_reason,
        exception_budget_digest=value.exception_budget_digest,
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
    if decision is not None:
        session.add(decision)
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
        .where(approval.company_id == company_id, remaining > 0)
    )
    if warehouse_id is not None:
        query = query.where(approval.warehouse_id == warehouse_id)
    return query
