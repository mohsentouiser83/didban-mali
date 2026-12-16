"""Commercial margins for evidenced items, customers and sales channels."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Literal
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import digest
from didban.ledger.ledger_reports import Filters
from didban.reporting import delivery_margin
from didban.settlement import service as settlements

By = Literal["item", "customer", "channel"]
Movement = delivery_margin.Delivery | delivery_margin.Return
_POLICY = "sourced_commercial_margin_v1"


@dataclass(frozen=True)
class Collection:
    open_irr: str
    overdue_irr: str
    undated_irr: str


@dataclass(frozen=True)
class Group:
    id: uuid.UUID | None
    name: str
    net_revenue_irr: str
    net_cost_irr: str
    gross_profit_irr: str
    collection: Collection | None
    evidence_path: str


@dataclass(frozen=True)
class Report:
    by: By
    period: delivery_margin.Period
    groups: tuple[Group, ...]
    allocated_margin_irr: str | None
    unallocated_ledger_irr: str | None
    coverage_limits: tuple[str, ...]
    source_version: str
    export_path: str
    policy_version: str = _POLICY


@dataclass(frozen=True)
class Evidence:
    source_version: str
    group: Group
    rows: tuple[Movement, ...]
    total: int
    open_invoices: tuple[settlements.OpenItem, ...]
    open_invoice_total: int


@dataclass
class _Group:
    name: str
    revenue: int
    cost: int
    rows: list[Movement]


def _key(row: Movement, by: By) -> tuple[uuid.UUID | None, str]:
    if by == "item":
        return row.item_id, row.item_name
    if by == "customer":
        return row.customer_id, row.customer_name or "طرف حساب نامشخص"
    return row.sales_channel_id, row.sales_channel_name or "کانال فروش نامشخص"


def _query(period: delivery_margin.Period) -> str:
    filters = {"start_date": period.start_date, "end_date": period.end_date}
    if period.branch_id is not None:
        filters["branch_id"] = period.branch_id
    return urlencode(filters)


def _collection(invoices: list[settlements.OpenItem]) -> Collection:
    return Collection(
        str(sum(int(invoice.open_irr) for invoice in invoices)),
        str(sum(int(invoice.open_irr) for invoice in invoices if (invoice.days_overdue or 0) > 0)),
        str(sum(int(invoice.open_irr) for invoice in invoices if invoice.due_date is None)),
    )


def _aggregate(
    delivered: tuple[delivery_margin.Delivery, ...],
    returned: tuple[delivery_margin.Return, ...],
    by: By,
) -> dict[uuid.UUID | None, _Group]:
    grouped = {}
    for row in (*returned, *delivered):
        id_, name = _key(row, by)
        group = grouped.setdefault(id_, _Group(name, 0, 0, []))
        group.rows.append(row)
        if isinstance(row, delivery_margin.Delivery):
            group.name = name
            group.revenue += int(row.revenue_irr)
            group.revenue += sum(int(effect.revenue_irr) for effect in row.advance_rate_adjustments)
            group.cost += int(row.cost_irr)
        else:
            group.revenue += int(row.revenue_change_irr)
            group.cost += int(row.cost_change_irr)
    return grouped


def _read(
    session: Session,
    access: CompanyAccess,
    by: By,
    filters: Filters,
) -> tuple[Report, dict[uuid.UUID | None, _Group], dict[uuid.UUID, list[settlements.OpenItem]]]:
    delivery_margin.authorize(session, access)
    if by == "channel":
        access.require("dimensions", "view")
    elif by == "customer":
        access.require("counterparties", "view")
    evidence = delivery_margin.period(session, access, filters)
    period = evidence.period
    returns = delivery_margin.matched_returns(session, access, evidence.adjustments)
    grouped = _aggregate(evidence.deliveries, returns, by)
    limits = (*period.coverage_limits, "gross_margin_excludes_operating_fees")
    attached_returns = sum(
        int(row.revenue_change_irr) - int(row.cost_change_irr) for row in returns
    )
    if period.sales_return_irr is not None and attached_returns != int(period.sales_return_irr):
        limits += ("unallocated_sales_returns",)
    if by == "channel" and None in grouped:
        limits += ("unassigned_sales_channels",)
    invoices: dict[uuid.UUID, list[settlements.OpenItem]] = defaultdict(list)
    can_read_collections = all(
        access.can(module, "view") for module in ("settlements", "counterparties")
    )
    if by == "customer" and not can_read_collections:
        limits += ("collection_scope_unavailable",)
    if by == "customer" and can_read_collections and period.ledger_margin_irr is not None:
        for invoice in settlements.open_items(
            session,
            access,
            direction="receipt",
            as_of=period.end_date,
            branch_id=period.branch_id,
        ):
            if invoice.counterparty_id in grouped:
                invoices[invoice.counterparty_id].append(invoice)
        if any(invoice.due_date is None for rows in invoices.values() for invoice in rows):
            limits += ("collection_due_dates_unavailable",)

    version = digest(
        (
            _POLICY,
            by,
            period.source_version,
            limits,
            [asdict(row) for row in returns],
            {str(id_): [asdict(invoice) for invoice in rows] for id_, rows in invoices.items()},
        )
    )
    base = f"/api/companies/{access.company_id}/financial-review/profitability/{by}"
    query = f"{_query(period)}&source_version={version}"
    path = f"{base}/evidence?{query}"
    groups = tuple(
        Group(
            id_,
            row.name,
            str(row.revenue),
            str(row.cost),
            str(row.revenue - row.cost),
            _collection(invoices[id_])
            if by == "customer" and can_read_collections and id_ is not None
            else None,
            f"{path}&group_id={id_}" if id_ is not None else f"{path}&unassigned=true",
        )
        for id_, row in sorted(
            grouped.items(), key=lambda pair: (-pair[1].revenue, pair[1].name, str(pair[0]))
        )
    )
    ledger_margin = period.ledger_margin_irr
    allocated = sum(int(row.gross_profit_irr) for row in groups)
    report = Report(
        by,
        period,
        groups,
        str(allocated) if ledger_margin is not None else None,
        str(int(ledger_margin) - allocated) if ledger_margin is not None else None,
        limits,
        version,
        f"{base}/export?{query}",
    )
    return report, grouped, invoices


def report(session: Session, access: CompanyAccess, by: By, filters: Filters) -> Report:
    return _read(session, access, by, filters)[0]


def evidence(
    session: Session,
    access: CompanyAccess,
    by: By,
    filters: Filters,
    *,
    source_version: str,
    group_id: uuid.UUID | None,
    unassigned: bool,
    offset: int,
    limit: int,
) -> Evidence:
    if (group_id is None) != unassigned:
        raise InvalidInputError("select one group or the unassigned channel", field_name="group_id")
    result, groups, invoices = _read(session, access, by, filters)
    if result.source_version != source_version:
        raise ConflictError("profitability evidence changed", field_name="source_version")
    group = next((row for row in result.groups if row.id == group_id), None)
    if group is None:
        raise NotFoundError("profitability group not found")
    rows = groups[group_id].rows
    open_invoices = invoices.get(group_id, []) if group_id is not None else []
    return Evidence(
        source_version,
        group,
        tuple(rows[offset : offset + limit]),
        len(rows),
        tuple(open_invoices[offset : offset + limit]),
        len(open_invoices),
    )
