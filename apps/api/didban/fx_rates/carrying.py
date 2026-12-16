"""Dated carrying changes for foreign invoice settlements and reports."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Numeric, Uuid, column, func, or_, select, table, text
from sqlalchemy.orm import Session

timeline = table(
    "fx_invoice_carrying_timeline",
    column("company_id", Uuid),
    column("journal_id", Uuid),
    column("invoice_id", Uuid),
    column("revalued_on", Date),
    column("reversal_date", Date),
    column("delta_irr", Numeric),
    column("rate_irr", Numeric),
).c


@dataclass(frozen=True)
class CarryingChange:
    delta_irr: Decimal
    rate_irr: Decimal
    day: date


def effective(cutoff: date | None):
    if cutoff is None:
        return timeline.reversal_date.is_(None)
    return (timeline.revalued_on <= cutoff) & or_(
        timeline.reversal_date.is_(None),
        timeline.reversal_date > cutoff,
    )


def changes(
    session: Session,
    company_id: uuid.UUID,
    invoice_ids: set[uuid.UUID],
    cutoff: date | None,
) -> dict[uuid.UUID, CarryingChange]:
    if not invoice_ids:
        return {}
    query = (
        select(
            timeline.invoice_id,
            func.sum(timeline.delta_irr).over(partition_by=timeline.invoice_id),
            timeline.rate_irr,
            timeline.revalued_on,
        )
        .where(
            timeline.company_id == company_id,
            timeline.invoice_id.in_(invoice_ids),
            effective(cutoff),
        )
        .distinct(timeline.invoice_id)
        .order_by(
            timeline.invoice_id,
            timeline.revalued_on.desc(),
            timeline.journal_id.desc(),
        )
    )
    return {
        invoice_id: CarryingChange(delta, rate, day)
        for invoice_id, delta, rate, day in session.execute(query)
    }


def lock_invoices_book(session: Session, company_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.fx.invoices:{company_id}"},
    )
