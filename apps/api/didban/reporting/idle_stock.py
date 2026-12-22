"""Value inactive owned stock using the same evidence as the inventory reports."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date
from urllib.parse import urlencode

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, NotFoundError
from didban.inventory import reports
from didban.ledger.journal_inputs import digest, money
from didban.persistence.models import Company


@dataclass(frozen=True)
class Row:
    position: reports.StockWatchRow
    value_irr: str | None
    evidence_path: str


@dataclass(frozen=True)
class Report:
    as_of: date
    idle_days: int
    total_positions: int
    gross_idle_stock_value_irr: str | None
    rows: tuple[Row, ...]
    coverage_limits: tuple[str, ...]
    source_version: str
    export_path: str
    policy_version: int = 1


def _position_key(
    row: reports.StockWatchRow,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID | None, uuid.UUID | None, str]:
    return row.item_id, row.warehouse_id, row.branch_id, row.lot_id, row.stock_state


def _evidence_path(
    access: CompanyAccess, through_date: date, row: reports.StockWatchRow
) -> str:
    filters = dict(
        end_date=through_date,
        item_id=row.item_id,
        warehouse_id=row.warehouse_id,
        branch_id=row.branch_id,
        lot_id=row.lot_id,
        stock_state=row.stock_state,
    )
    query = urlencode({key: value for key, value in filters.items() if value is not None})
    return f"/api/companies/{access.company_id}/inventory/cardex?{query}"


def _rows(
    session: Session,
    access: CompanyAccess,
    as_of: date,
    idle_days: int,
    filters: reports.StockFilters,
) -> tuple[Row, ...]:
    idle = tuple(
        row
        for row in reports.stock_watch(
            session, access, filters=filters, as_of=as_of, idle_days=idle_days,
            expiry_days=0, limit=None, offset=0,
        )
        if row.idle
    )
    if not idle:
        return ()
    events = reports.owned_stock_events(access, filters, as_of).c
    position = (
        events.item_id, events.warehouse_id, events.branch_id, events.lot_id, events.stock_state,
    )
    value = func.sum(case((events.direction == "out", -events.value_irr), else_=events.value_irr))
    values = {
        (item, warehouse, branch, lot, state): amount
        for item, warehouse, branch, lot, state, amount in session.execute(
            select(*position, value).group_by(*position)
        )
    }
    return tuple(
        Row(row, money(amount) if amount is not None else None, _evidence_path(access, as_of, row))
        for row in idle
        for amount in (values.get(_position_key(row)),)
    )


def read(
    session: Session,
    access: CompanyAccess,
    *,
    as_of: date,
    idle_days: int,
    branch_id: uuid.UUID | None,
    limit: int | None,
    offset: int,
    source_version: str | None = None,
) -> Report:
    access.require("idle_stock", "view")
    access.require("inventory", "view")
    profile = session.scalar(select(Company.profile).where(Company.id == access.company_id))
    if profile != "commercial" or (branch_id is not None and not access.can_see_branch(branch_id)):
        raise NotFoundError("commercial idle stock review not found")
    rows = _rows(session, access, as_of, idle_days, reports.StockFilters(branch_id=branch_id))
    ordered = tuple(sorted(rows, key=lambda row: -int(row.value_irr or 0)))
    limits = ("gross_cost_basis", "stock_in_transit_excluded", "cash_realization_unestimated")
    if branch_id is not None or access.branch_scope != "all":
        limits += ("branch_scope",)
    complete = all(row.value_irr is not None for row in rows)
    if not complete:
        limits += ("idle_stock_value_unavailable",)
    version = digest(
        (access.company_id, as_of, idle_days, branch_id, limits, list(map(asdict, ordered)))
    )
    if source_version is not None and source_version != version:
        raise ConflictError("idle stock evidence changed", field_name="source_version")
    total = sum(int(row.value_irr or 0) for row in rows) if complete else None
    export = f"/api/companies/{access.company_id}/financial-review/idle-stock/export"
    query = {"as_of": as_of, "idle_days": idle_days, "source_version": version}
    if branch_id is not None:
        query["branch_id"] = branch_id
    end = offset + limit if limit is not None else None
    return Report(
        as_of, idle_days, len(rows), str(total) if total is not None else None,
        ordered[offset:end], limits, version, f"{export}?{urlencode(query)}",
    )
