"""Posted payments and return credits that reduce sales and purchase invoice balances."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from sqlalchemy import Date, Numeric, String, Uuid, and_, cast, column, func, or_, select, table
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnClause, ColumnElement

from didban.access.service import CompanyAccess
from didban.fx_rates import carrying
from didban.persistence.journal_models import JournalVersion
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
from didban.persistence.settlement_models import OpeningInvoice
from didban.persistence.stage2_models import TradeReturn
from didban.persistence.trade_document_models import TradeDocument
from didban.settlement.adjustment_evidence import effective as effective_adjustments
from didban.settlement.opening_invoices import active as opening_invoice_active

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
        select(func.coalesce(func.sum(fulfilled.relieved_irr + fulfilled.discount_irr), 0))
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
    for_company_credit_decision: bool = False,
) -> tuple[Decimal, Decimal]:
    """Read receivables and unbilled sales together so billing cannot count twice."""
    if for_company_credit_decision:
        access.require("sales", "approve")
    else:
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
    adjustments = effective_adjustments(access.company_id, as_of).subquery()
    adjustment = adjustments.c.operation
    debt_reductions = select(func.coalesce(func.sum(
        cast(adjustment["amount_irr"].as_string(), Numeric)
    ), 0)).where(
        adjustment["direction"].as_string() == "receipt",
        adjustment["target_invoice_id"].as_string() == cast(receivable.invoice_id, String),
    ).correlate(receivable).scalar_subquery()
    revaluation = select(func.coalesce(func.sum(carrying.timeline.delta_irr), 0)).where(
        carrying.timeline.company_id == access.company_id,
        carrying.timeline.invoice_id == receivable.invoice_id, carrying.effective(as_of),
    ).correlate(receivable).scalar_subquery()
    open_invoices = (
        select(func.coalesce(func.sum(func.greatest(
            receivable.amount_irr + revaluation - paid - credit - debt_reductions, 0,
        )), 0))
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
    opening_paid = select(func.coalesce(func.sum(timeline.amount_irr), 0)).where(
        timeline.company_id == OpeningInvoice.company_id,
        timeline.sales_invoice_id == OpeningInvoice.id,
        timeline.settlement_date <= as_of,
        or_(timeline.reversal_date.is_(None), timeline.reversal_date > as_of),
    ).correlate(OpeningInvoice).scalar_subquery()
    opening_reduction = select(func.coalesce(func.sum(
        cast(adjustment["amount_irr"].as_string(), Numeric)
    ), 0)).where(
        adjustment["direction"].as_string() == "receipt",
        adjustment["target_invoice_id"].as_string() == cast(OpeningInvoice.id, String),
    ).correlate(OpeningInvoice).scalar_subquery()
    opening_revaluation = select(func.coalesce(func.sum(carrying.timeline.delta_irr), 0)).where(
        carrying.timeline.company_id == OpeningInvoice.company_id,
        carrying.timeline.invoice_id == OpeningInvoice.id,
        carrying.effective(as_of),
    ).correlate(OpeningInvoice).scalar_subquery()
    opening = select(func.coalesce(func.sum(func.greatest(
        OpeningInvoice.amount_irr + opening_revaluation - opening_paid - opening_reduction, 0,
    )), 0)).where(
        OpeningInvoice.company_id == access.company_id, OpeningInvoice.direction == "receipt",
        OpeningInvoice.counterparty_id == customer_id, OpeningInvoice.recognized_on <= as_of,
        opening_invoice_active(as_of),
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
    if access.branch_scope != "all" and not for_company_credit_decision:
        open_invoices = open_invoices.where(invoice.branch_id.in_(access.branch_ids))
        opening = opening.where(OpeningInvoice.branch_id.in_(access.branch_ids))
        unbilled = unbilled.where(delivery.branch_id.in_(access.branch_ids))
    receivable_irr, unbilled_irr = session.execute(
        select(
            open_invoices.scalar_subquery() + opening.scalar_subquery(),
            unbilled.scalar_subquery(),
        )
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
    original_currency: bool = False,
) -> dict[uuid.UUID, Decimal]:
    if not invoice_ids:
        return {}
    if direction == "receipt":
        posting = SalesReturnPosting
        reduction = (
            posting.original_amount - func.coalesce(posting.credit_original_amount, 0)
            if original_currency else posting.receivable_reduction_irr
        )
    else:
        posting = PurchaseReturnPosting
        reduction = (posting.original_amount - func.coalesce(posting.credit_original_amount, 0)
                     if original_currency else posting.payable_reduction_irr)
    query = (
        select(posting.invoice_id, func.coalesce(func.sum(reduction), 0))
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
    result = dict(session.execute(query).tuples().all())
    operation = JournalVersion.operation
    requested = {str(invoice_id): invoice_id for invoice_id in invoice_ids}
    for row in session.scalars(effective_adjustments(company_id, as_of).where(
        operation["direction"].as_string() == direction,
        operation["target_invoice_id"].as_string().in_(requested),
    )):
        target = requested[row["target_invoice_id"]]
        amount = (
            (row.get("foreign_credit") or {}).get("original_amount", "0")
            if original_currency else row["amount_irr"]
        )
        result[target] = result.get(target, Decimal(0)) + Decimal(amount)
    return result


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
    ids = {invoice.invoice_id} if invoice.currency_code else set()
    change = carrying.changes(session, invoice.company_id, ids, None).get(invoice.invoice_id)
    with localcontext(prec=50):
        return (
            invoice.amount_irr
            + (change.delta_irr if change else Decimal(0))
            - settled.get(invoice.invoice_id, 0)
            - credits.get(invoice.invoice_id, 0)
        )
