"""Dated original-currency balances for customer return liabilities."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import localcontext

from sqlalchemy import Date, Numeric, Uuid, column, func, or_, select, table
from sqlalchemy.orm import Session

from didban.fx_rates import carrying
from didban.ledger.journal_inputs import money
from didban.persistence.purchase_invoice_models import PurchaseReturnPosting
from didban.persistence.sales_invoice_models import SalesReturnPosting

timeline = table(
    "foreign_return_credit_timeline",
    column("company_id", Uuid),
    column("return_id", Uuid),
    column("journal_id", Uuid),
    column("document_date", Date),
    column("reversal_date", Date),
    column("original_amount", Numeric),
    column("carrying_reduction_irr", Numeric),
).c


@dataclass(frozen=True)
class CreditBalance:
    currency_code: str
    open_original_amount: str
    open_irr: str
    carrying_rate_irr: str


def has_later_activity(
    session: Session,
    company_id: uuid.UUID,
    return_id: uuid.UUID,
    day: date,
) -> bool:
    return bool(
        session.scalar(
            select(
                select(timeline.journal_id)
                .where(
                    timeline.company_id == company_id,
                    timeline.return_id == return_id,
                    or_(timeline.document_date > day, timeline.reversal_date > day),
                )
                .exists()
            )
        )
    )


def balance(
    session: Session,
    posting: SalesReturnPosting | PurchaseReturnPosting,
    day: date,
    *,
    excluding: uuid.UUID | None = None,
) -> CreditBalance:
    used_original, used_irr = session.execute(
        select(
            func.coalesce(func.sum(timeline.original_amount), 0),
            func.coalesce(func.sum(timeline.carrying_reduction_irr), 0),
        ).where(
            timeline.company_id == posting.company_id,
            timeline.return_id == posting.return_id,
            timeline.document_date <= day,
            or_(timeline.reversal_date.is_(None), timeline.reversal_date > day),
            timeline.journal_id != excluding if excluding else True,
        )
    ).one()
    changes = carrying.changes(session, posting.company_id, {posting.return_id}, day)
    effect = changes.get(posting.return_id)
    with localcontext(prec=65):
        remaining = posting.credit_original_amount - used_original
        delta = effect.delta_irr if effect else 0
        initial = (
            posting.customer_credit_irr
            if isinstance(posting, SalesReturnPosting)
            else posting.supplier_claim_irr
        )
        carrying_value = initial + delta - used_irr
    return CreditBalance(
        posting.credit_currency_code,
        money(remaining),
        money(carrying_value),
        money(effect.rate_irr if effect else posting.credit_rate_irr),
    )
