"""Posted payments and return credits that reduce sales and purchase invoice balances."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from sqlalchemy import Date, Numeric, Uuid, and_, column, func, or_, select, table
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnClause, ColumnElement

from didban.access.service import CompanyAccess
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoicePayable,
    PurchaseReturnPosting,
)
from didban.persistence.sales_dispatch_models import SalesDispatchLine, SalesDispatchPosted
from didban.persistence.sales_invoice_models import (
    SalesInvoiceAllocation,
    SalesInvoiceDeliveryAllocation,
    SalesInvoiceDeliveryObligation,
    SalesInvoiceReceivable,
    SalesReturnPosting,
)
from didban.persistence.stage2_models import TradeReturn
from didban.persistence.trade_document_models import TradeDocument

_timeline = table(
    "settlement_allocation_timeline",
    column("company_id", Uuid),
    column("sales_invoice_id", Uuid),
    column("purchase_invoice_id", Uuid),
    column("amount_irr", Numeric),
    column("settlement_date", Date),
    column("reversal_date", Date),
    column("original_amount", Numeric),
)
_posted_advances = table(
    "posted_advance_applications",
    column("company_id", Uuid),
    column("settlement_id", Uuid),
    column("amount_irr", Numeric),
)


def applied_advance(session: Session, company_id: uuid.UUID, settlement_id: uuid.UUID) -> Decimal:
    columns = _posted_advances.c
    amount = session.scalar(
        select(func.sum(columns.amount_irr)).where(
            columns.company_id == company_id,
            columns.settlement_id == settlement_id,
        )
    )
    return amount if amount is not None else Decimal(0)


def _billed_delivery_value(as_of: date) -> ColumnElement[Decimal]:
    line = SalesDispatchLine
    matched, fulfilled = SalesInvoiceAllocation, SalesInvoiceDeliveryAllocation
    obligation, invoice = SalesInvoiceDeliveryObligation, TradeDocument
    after = (
        select(func.coalesce(func.sum(matched.cleared_irr), 0))
        .join(
            invoice,
            and_(invoice.company_id == matched.company_id, invoice.id == matched.invoice_id),
        )
        .where(
            matched.company_id == line.company_id,
            matched.dispatch_line_id == line.dispatch_line_id,
            invoice.document_date <= as_of,
        )
        .correlate(line)
        .scalar_subquery()
    )
    before = (
        select(func.coalesce(func.sum(fulfilled.relieved_irr), 0))
        .join(
            obligation,
            and_(
                obligation.company_id == fulfilled.company_id,
                obligation.invoice_line_id == fulfilled.invoice_line_id,
            ),
        )
        .join(
            invoice,
            and_(
                invoice.company_id == obligation.company_id,
                invoice.id == obligation.invoice_id,
            ),
        )
        .where(
            fulfilled.company_id == line.company_id,
            fulfilled.dispatch_line_id == line.dispatch_line_id,
            invoice.document_date <= as_of,
        )
        .correlate(line)
        .scalar_subquery()
    )
    return after + before


def customer_posted_exposure(
    session: Session,
    access: CompanyAccess,
    *,
    customer_id: uuid.UUID,
    as_of: date,
) -> tuple[Decimal, Decimal]:
    """Read receivables and unbilled sales together so billing cannot count twice."""
    access.require("settlements", "view")
    access.require("sales", "view")
    receivable, invoice = SalesInvoiceReceivable, TradeDocument
    timeline = _timeline.c
    paid = (
        select(func.coalesce(func.sum(timeline.amount_irr), 0))
        .where(
            timeline.company_id == receivable.company_id,
            timeline.sales_invoice_id == receivable.invoice_id,
            timeline.settlement_date <= as_of,
            or_(timeline.reversal_date.is_(None), timeline.reversal_date > as_of),
        )
        .correlate(receivable)
        .scalar_subquery()
    )
    returned = SalesReturnPosting
    credit = (
        select(func.coalesce(func.sum(returned.receivable_reduction_irr), 0))
        .join(
            TradeReturn,
            and_(
                TradeReturn.company_id == returned.company_id,
                TradeReturn.id == returned.return_id,
            ),
        )
        .where(
            returned.company_id == receivable.company_id,
            returned.invoice_id == receivable.invoice_id,
            TradeReturn.document_date <= as_of,
        )
        .correlate(receivable)
        .scalar_subquery()
    )
    open_invoices = (
        select(func.coalesce(func.sum(func.greatest(receivable.amount_irr - paid - credit, 0)), 0))
        .join(
            invoice,
            and_(
                invoice.company_id == receivable.company_id,
                invoice.id == receivable.invoice_id,
            ),
        )
        .where(
            receivable.company_id == access.company_id,
            receivable.customer_id == customer_id,
            invoice.document_date <= as_of,
        )
    )
    line, delivery = SalesDispatchLine, SalesDispatchPosted
    unbilled = (
        select(func.coalesce(func.sum(line.revenue_irr - _billed_delivery_value(as_of)), 0))
        .join(
            delivery,
            and_(
                delivery.company_id == line.company_id,
                delivery.dispatch_id == line.dispatch_id,
            ),
        )
        .where(
            delivery.company_id == access.company_id,
            delivery.customer_id == customer_id,
            delivery.document_date <= as_of,
        )
    )
    if access.branch_scope != "all":
        open_invoices = open_invoices.where(invoice.branch_id.in_(access.branch_ids))
        unbilled = unbilled.where(delivery.branch_id.in_(access.branch_ids))
    receivable_irr, unbilled_irr = session.execute(
        select(open_invoices.scalar_subquery(), unbilled.scalar_subquery())
    ).one()
    return receivable_irr, unbilled_irr


def _invoice_column(direction: Literal["receipt", "payment"]) -> ColumnClause[uuid.UUID]:
    return (
        _timeline.c.sales_invoice_id if direction == "receipt" else _timeline.c.purchase_invoice_id
    )


def settled_amounts(
    session: Session,
    company_id: uuid.UUID,
    invoice_ids: Sequence[uuid.UUID],
    *,
    direction: Literal["receipt", "payment"],
    as_of: date | None = None,
    original_currency: bool = False,
) -> dict[uuid.UUID, Decimal]:
    if not invoice_ids:
        return {}
    target = _invoice_column(direction)
    timeline = _timeline.c
    amount = timeline.original_amount if original_currency else timeline.amount_irr
    query = (
        select(target, func.sum(amount))
        .where(timeline.company_id == company_id, target.in_(invoice_ids), amount.is_not(None))
        .group_by(target)
    )
    if as_of is None:
        query = query.where(timeline.reversal_date.is_(None))
    else:
        query = query.where(
            timeline.settlement_date <= as_of,
            or_(timeline.reversal_date.is_(None), timeline.reversal_date > as_of),
        )
    return dict(session.execute(query).tuples().all())


def invoices_reversed_after(
    session: Session,
    company_id: uuid.UUID,
    invoice_ids: Sequence[uuid.UUID],
    *,
    direction: Literal["receipt", "payment"],
    cutoff: date,
) -> set[uuid.UUID]:
    if not invoice_ids:
        return set()
    target = _invoice_column(direction)
    return set(
        session.scalars(
            select(target).where(
                _timeline.c.company_id == company_id,
                target.in_(invoice_ids),
                _timeline.c.reversal_date > cutoff,
            )
        )
    )


def has_later_settlement_effect(
    session: Session, company_id: uuid.UUID, invoice_id: uuid.UUID, cutoff: date
) -> bool:
    return bool(
        session.scalar(
            select(func.didban_has_later_settlement_effect(company_id, invoice_id, cutoff))
        )
    )


def credited_amounts(
    session: Session,
    company_id: uuid.UUID,
    invoice_ids: Sequence[uuid.UUID],
    *,
    direction: Literal["receipt", "payment"],
    as_of: date | None = None,
) -> dict[uuid.UUID, Decimal]:
    if not invoice_ids:
        return {}
    if direction == "receipt":
        posting, reduction = SalesReturnPosting, SalesReturnPosting.receivable_reduction_irr
    else:
        posting, reduction = PurchaseReturnPosting, PurchaseReturnPosting.payable_reduction_irr
    query = (
        select(posting.invoice_id, func.sum(reduction))
        .where(posting.company_id == company_id, posting.invoice_id.in_(invoice_ids))
        .group_by(posting.invoice_id)
    )
    if as_of is not None:
        query = query.join(
            TradeReturn,
            and_(
                TradeReturn.company_id == posting.company_id,
                TradeReturn.id == posting.return_id,
            ),
        ).where(TradeReturn.document_date <= as_of)
    return dict(session.execute(query).tuples().all())


def outstanding(
    session: Session,
    invoice: SalesInvoiceReceivable | PurchaseInvoicePayable,
) -> Decimal:
    direction = "receipt" if isinstance(invoice, SalesInvoiceReceivable) else "payment"
    settled = settled_amounts(
        session, invoice.company_id, [invoice.invoice_id], direction=direction
    )
    credits = credited_amounts(
        session,
        invoice.company_id,
        [invoice.invoice_id],
        direction=direction,
    )
    with localcontext(prec=50):
        return (
            invoice.amount_irr
            - settled.get(invoice.invoice_id, 0)
            - credits.get(invoice.invoice_id, 0)
        )
