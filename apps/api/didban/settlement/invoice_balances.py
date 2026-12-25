"""Posted payments and return credits that reduce sales and purchase invoice balances."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from sqlalchemy import Date, Numeric, Uuid, and_, column, func, or_, select, table
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnClause

from didban.fx_rates import carrying
from didban.persistence.journal_models import JournalVersion
from didban.persistence.purchase_invoice_models import (
    PurchaseInvoicePayable,
    PurchaseReturnPosting,
)
from didban.persistence.sales_invoice_models import (
    SalesInvoiceReceivable,
    SalesReturnPosting,
)
from didban.persistence.stage2_models import TradeReturn
from didban.settlement.adjustment_evidence import effective as effective_adjustments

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
