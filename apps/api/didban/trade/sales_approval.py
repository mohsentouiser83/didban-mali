"""Review and approve the exact sales order version."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.company import service as company_settings
from didban.errors import ConflictError
from didban.ledger.journal_inputs import digest
from didban.persistence.trade_models import SalesOrderConfirmation, TradeOrder
from didban.trade import documents, orders


def approval_details(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
) -> tuple[TradeOrder, SalesOrderConfirmation | None]:
    order = orders.get_order(session, access, kind="sale", order_id=order_id)
    return order, session.get(SalesOrderConfirmation, (access.company_id, order_id))


def review_digest(order: TradeOrder) -> str:
    return digest((order.id, order.version, order.request_digest))


def approve(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> tuple[TradeOrder, SalesOrderConfirmation]:
    access = orders.lock_current_membership(session, access)
    access.require("sales_orders", "approve")
    order = orders.get_order(session, access, kind="sale", order_id=order_id)
    if (version, approved_digest) != (order.version, review_digest(order)):
        raise ConflictError("order version changed", field_name="version")
    documents.lock_order_documents(session, access.company_id, order_id)
    recorded = session.get(SalesOrderConfirmation, (access.company_id, order_id))
    if recorded is not None:
        return order, recorded
    master_data.require_reference(
        session,
        access,
        kind="counterparty",
        record_id=order.counterparty_id,
        field_name="counterparty_id",
        branch_id=order.branch_id,
    )
    company_settings.issue_document_number(
        session, access, "sales_order", order.id, order.order_date
    )
    confirmation = SalesOrderConfirmation(
        company_id=access.company_id,
        order_id=order.id,
        order_version=version,
        order_digest=approved_digest,
        approved_by=access.actor.user_id,
        basis={"as_of": order.order_date.isoformat()},
    )
    session.add(confirmation)
    session.flush()
    record_audit(session, access, event="sales_order.confirmed", detail={"order_id": str(order.id)})
    return order, confirmation
