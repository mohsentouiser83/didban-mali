"""Outstanding billed quantities and fulfillment effects for commercial sales."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Numeric, Uuid, and_, column, func, select, table
from sqlalchemy.orm import Session

from didban.errors import InvalidInputError
from didban.persistence.models import FiscalPeriod
from didban.persistence.sales_dispatch_models import SalesDispatchLine
from didban.persistence.sales_invoice_models import (
    SalesInvoiceDeliveryAllocation,
    SalesInvoiceDeliveryObligation,
)

billed_deliveries = table(
    "sales_billed_deliveries",
    column("company_id", Uuid),
    column("invoice_id", Uuid),
    column("invoice_line_id", Uuid),
    column("dispatch_line_id", Uuid),
    column("quantity", Numeric),
    column("net_irr", Numeric),
).c


def require_supported_fiscal_start(
    session: Session, company_id: uuid.UUID, document_date: date
) -> date:
    fiscal_start = session.scalar(
        select(FiscalPeriod.start_date).where(
            FiscalPeriod.company_id == company_id,
            FiscalPeriod.start_date <= document_date,
            FiscalPeriod.end_date >= document_date,
        )
    )
    if fiscal_start is None:
        raise InvalidInputError("create a fiscal period for this date", field_name="document_date")
    if fiscal_start < date(2025, 3, 21):
        raise InvalidInputError(
            "this sales policy requires a fiscal year starting from Farvardin 1404",
            field_name="document_date",
        )
    return fiscal_start


def open_quantities(
    session: Session, company_id: uuid.UUID, order_id: uuid.UUID
) -> dict[uuid.UUID, Decimal]:
    """Return all undelivered billed quantities by order line under the order lock."""
    obligation = SalesInvoiceDeliveryObligation
    fulfilled = SalesInvoiceDeliveryAllocation
    delivered = (
        select(func.sum(fulfilled.quantity))
        .where(
            fulfilled.company_id == obligation.company_id,
            fulfilled.invoice_line_id == obligation.invoice_line_id,
        )
        .correlate(obligation)
        .scalar_subquery()
    )
    query = (
        select(
            obligation.order_line_id, func.sum(obligation.quantity - func.coalesce(delivered, 0))
        )
        .where(obligation.company_id == company_id, obligation.order_id == order_id)
        .group_by(obligation.order_line_id)
    )
    return dict(session.execute(query).tuples().all())


def dispatch_fulfillment_totals(
    session: Session, company_id: uuid.UUID, dispatch_ids: set[uuid.UUID]
) -> list[tuple[uuid.UUID, uuid.UUID, Decimal, Decimal]]:
    fulfilled = SalesInvoiceDeliveryAllocation
    line = SalesDispatchLine
    query = (
        select(
            line.dispatch_id,
            line.dispatch_line_id,
            func.sum(fulfilled.quantity),
            func.sum(fulfilled.relieved_irr + fulfilled.discount_irr),
        )
        .join(
            fulfilled,
            and_(
                fulfilled.company_id == line.company_id,
                fulfilled.dispatch_line_id == line.dispatch_line_id,
            ),
        )
        .where(line.company_id == company_id, line.dispatch_id.in_(dispatch_ids))
        .group_by(line.dispatch_id, line.dispatch_line_id)
    )
    return list(session.execute(query).tuples())


def remaining_amount(
    session: Session, company_id: uuid.UUID, invoice_id: uuid.UUID, billed_irr: Decimal
) -> Decimal:
    obligation = SalesInvoiceDeliveryObligation
    fulfilled = SalesInvoiceDeliveryAllocation
    relieved = session.scalar(
        select(func.sum(fulfilled.relieved_irr))
        .join(
            obligation,
            and_(
                obligation.company_id == fulfilled.company_id,
                obligation.invoice_line_id == fulfilled.invoice_line_id,
            ),
        )
        .where(obligation.company_id == company_id, obligation.invoice_id == invoice_id)
    )
    return billed_irr - (relieved or Decimal(0))
