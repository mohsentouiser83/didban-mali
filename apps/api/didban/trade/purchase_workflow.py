"""Read the purchasing work list across requisitions and orders."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, case, func, literal, select, union_all
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.inventory.purchase_receipts import received_quantities_query
from didban.ledger.journal_inputs import money
from didban.persistence.purchase_invoice_models import PurchaseInvoicePayable
from didban.persistence.stage2_models import InventoryReplenishmentPolicy
from didban.persistence.trade_document_models import TradeDocumentLine
from didban.persistence.trade_models import (
    PurchaseOrderApproval,
    PurchaseRequisition,
    TradeOrder,
    TradeOrderLine,
)
from didban.trade import orders, requisitions

WorkflowStatus = Literal[
    "requested", "dismissed", "draft", "approved", "partial_receipt", "full_receipt", "completed"
]


@dataclass(frozen=True, slots=True)
class PurchaseWorkflowRow:
    id: UUID
    requisition_id: UUID | None
    order_id: UUID | None
    order_date: date
    status: WorkflowStatus
    counterparty_name: str | None
    item_id: UUID | None
    warehouse_id: UUID | None
    quantity: str | None
    subtotal_irr: str | None


def list_workflow(
    session: Session,
    access: CompanyAccess,
    *,
    status: WorkflowStatus | None,
    limit: int,
    offset: int,
) -> list[PurchaseWorkflowRow]:
    access.require("purchase_workflow", "view")
    order, line, approval = TradeOrder, TradeOrderLine, PurchaseOrderApproval
    request, policy = PurchaseRequisition, InventoryReplenishmentPolicy
    received = received_quantities_query(access.company_id).subquery()
    received_quantity = func.coalesce(received.c.received_quantity, 0)
    invoice_line, payable = TradeDocumentLine, PurchaseInvoicePayable
    invoiced = (
        select(invoice_line.order_line_id, func.sum(invoice_line.quantity).label("quantity"))
        .join(
            payable,
            and_(
                payable.company_id == invoice_line.company_id,
                payable.invoice_id == invoice_line.document_id,
            ),
        )
        .where(invoice_line.company_id == access.company_id)
        .group_by(invoice_line.order_line_id)
        .subquery()
    )
    totals = (
        select(
            line.order_id,
            func.sum(line.quantity * line.unit_price_irr).label("subtotal"),
            func.bool_or(received_quantity > 0).label("has_receipt"),
            func.bool_and(
                (received_quantity >= line.quantity) | line.asset_category_id.is_not(None)
            ).label("fully_received"),
            func.bool_and(func.coalesce(invoiced.c.quantity, 0) >= line.quantity).label(
                "fully_invoiced"
            ),
        )
        .outerjoin(received, received.c.order_line_id == line.id)
        .outerjoin(invoiced, invoiced.c.order_line_id == line.id)
        .where(line.company_id == access.company_id)
        .group_by(line.order_id)
        .subquery()
    )
    can_view_requests = access.can("inventory", "view")
    linked_request = literal(None)
    if can_view_requests:
        linked_request = (
            requisitions._scoped(access)
            .with_only_columns(request.id)
            .where(request.purchase_order_id == order.id, request.status == "converted")
            .correlate(order)
            .scalar_subquery()
        )
    order_rows = (
        orders._scope_orders(access, "purchase")
        .where(order.is_service.is_(False))
        .with_only_columns(
            order.id.label("id"),
            order.id.label("order_id"),
            linked_request.label("requisition_id"),
            order.order_date.label("order_date"),
            order.created_at.label("created_at"),
            case(
                (approval.order_id.is_(None), "draft"),
                (and_(totals.c.fully_received, totals.c.fully_invoiced), "completed"),
                (totals.c.fully_received, "full_receipt"),
                (totals.c.has_receipt, "partial_receipt"),
                else_="approved",
            ).label("status"),
            order.counterparty_name.label("counterparty_name"),
            literal(None).label("item_id"),
            literal(None).label("warehouse_id"),
            literal(None).label("quantity"),
            totals.c.subtotal.label("subtotal_irr"),
        )
        .join(totals, totals.c.order_id == order.id)
        .outerjoin(
            approval, and_(approval.company_id == order.company_id, approval.order_id == order.id)
        )
    )
    if can_view_requests:
        request_rows = (
            requisitions._scoped(access)
            .with_only_columns(
                request.id,
                literal(None),
                request.id,
                request.order_date,
                request.created_at,
                case((request.status == "pending", "requested"), else_="dismissed"),
                literal(None),
                policy.item_id,
                policy.warehouse_id,
                request.quantity,
                literal(None),
            )
            .where(request.status.in_(("pending", "dismissed")))
        )
        rows = union_all(order_rows, request_rows).subquery()
    else:
        rows = order_rows.subquery()
    query = select(rows)
    if status is not None:
        query = query.where(rows.c.status == status)
    query = (
        query.order_by(rows.c.order_date.desc(), rows.c.created_at.desc(), rows.c.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        PurchaseWorkflowRow(
            id=row.id,
            requisition_id=row.requisition_id,
            order_id=row.order_id,
            order_date=row.order_date,
            status=row.status,
            counterparty_name=row.counterparty_name,
            item_id=row.item_id,
            warehouse_id=row.warehouse_id,
            quantity=money(row.quantity) if row.quantity is not None else None,
            subtotal_irr=money(row.subtotal_irr) if row.subtotal_irr is not None else None,
        )
        for row in session.execute(query).mappings()
    ]
