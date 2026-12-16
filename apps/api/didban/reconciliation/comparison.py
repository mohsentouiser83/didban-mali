"""Read reconciliation totals and a page of discrepancies from one snapshot."""

from collections.abc import Sequence

from sqlalchemy import func, select, true
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import CTE, Exists


def discrepancy_page(
    session: Session,
    entries: CTE,
    accounts: CTE,
    configured: Exists,
    *,
    order_by: Sequence[str],
    offset: int,
    limit: int,
) -> Sequence[RowMapping]:
    row = entries.c
    differs = row.difference_irr != 0
    totals = select(
        func.coalesce(func.sum(row.subledger_irr), 0).label("subledger_total"),
        func.coalesce(func.sum(row.ledger_irr), 0).label("ledger_total"),
        func.coalesce(func.sum(row.difference_irr), 0).label("difference_total"),
        func.count().label("entry_count"),
        func.count().filter(differs).label("discrepancy_count"),
        configured.label("configured"),
        select(func.array_agg(accounts.c.account_id)).scalar_subquery().label("account_ids"),
    ).subquery()
    page = (
        select(entries)
        .where(differs, configured)
        .order_by(*(row[name] for name in order_by))
        .offset(offset)
        .limit(limit)
        .subquery()
    )
    return (
        session.execute(
            select(totals, page)
            .outerjoin(page, true())
            .order_by(*(page.c[name] for name in order_by))
        )
        .mappings()
        .all()
    )
