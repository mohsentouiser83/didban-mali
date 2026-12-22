"""Reconcile owned stock value with posted inventory control accounts."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import String, Uuid, case, cast, func, literal, null, select, union, union_all
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import CTE, Subquery

from didban.access.service import CompanyAccess
from didban.inventory.reports import StockFilters, owned_stock_events
from didban.ledger.fiscal_carryforward import line_branch
from didban.ledger.journal_inputs import money
from didban.ledger.journal_references import require_branch
from didban.ledger.journals import allowed_revisions, current_revision_join
from didban.ledger.ledger_reports import posted_lines_query
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.reconciliation.comparison import discrepancy_page

_INVENTORY_ROLES = ("inventory", "goods_in_transit", "inventory_landed_cost")
InventoryStatus = Literal["matched", "differences", "no_activity", "missing_inventory_account"]
CoverageLimit = Literal["branch_scope", "confidential_scope", "missing_inventory_account"]


@dataclass(frozen=True)
class StockDifference:
    document_date: date
    branch_id: uuid.UUID | None
    journal_id: uuid.UUID | None
    source_document_ids: tuple[uuid.UUID, ...]
    stock_irr: str
    ledger_irr: str
    difference_irr: str


@dataclass(frozen=True)
class InventoryReconciliation:
    through_date: date
    branch_id: uuid.UUID | None
    status: InventoryStatus
    coverage_limits: tuple[CoverageLimit, ...]
    stock_irr: str
    ledger_irr: str | None
    difference_irr: str | None
    control_account_ids: tuple[uuid.UUID, ...]
    discrepancy_count: int
    differences: tuple[StockDifference, ...]
    policy_version: int = 1


def _inventory_accounts(access: CompanyAccess, through_date: date) -> CTE:
    current = select(ChartAccountRole.account_id).where(
        ChartAccountRole.company_id == access.company_id,
        ChartAccountRole.role.in_(_INVENTORY_ROLES),
    )
    # Receipts and landed costs retain the accounts reviewed at posting.
    mapping = JournalVersion.operation["account_mappings"]
    historical = (
        select(
            case(
                (
                    Journal.purchase_receipt_id.is_not(None),
                    mapping["inventory"]["account_id"].as_string(),
                ),
                else_=mapping["inventory_landed_cost"]["account_id"].as_string(),
            )
        )
        .select_from(Journal)
        .join(JournalVersion, current_revision_join())
        .where(
            Journal.company_id == access.company_id,
            Journal.posted_at.is_not(None),
            JournalVersion.document_date <= through_date,
            Journal.purchase_receipt_id.is_not(None) | Journal.purchase_cost_id.is_not(None),
            *allowed_revisions(access),
        )
    )
    previous = select(ChartAccount.id).where(
        ChartAccount.company_id == access.company_id,
        cast(ChartAccount.id, String).in_(historical),
    )
    return union(current, previous).cte("inventory_control_accounts")


def _stock_and_ledger(
    access: CompanyAccess, through_date: date, branch_id: uuid.UUID | None, accounts: CTE
) -> Subquery:
    event = owned_stock_events(access, StockFilters(branch_id=branch_id), through_date).c
    zero = literal(0)
    null_uuid = cast(null(), Uuid)
    stock = select(
        event.document_date,
        event.branch_id,
        event.journal_id,
        case((event.journal_id.is_(None), event.source_document_id), else_=null_uuid).label(
            "unlinked_document_id"
        ),
        event.source_document_id,
        case((event.direction == "out", -event.value_irr), else_=event.value_irr).label(
            "stock_irr"
        ),
        zero.label("ledger_irr"),
    )
    visibility = allowed_revisions(access)
    if visibility:
        visible = (
            select(1)
            .select_from(Journal)
            .join(JournalVersion, current_revision_join())
            .where(
                Journal.company_id == access.company_id,
                Journal.id == event.journal_id,
                *visibility,
            )
            .exists()
        )
        stock = stock.where(event.journal_id.is_(None) | visible)

    ledger = posted_lines_query(
        select(
            JournalVersion.document_date,
            line_branch().label("branch_id"),
            Journal.id.label("journal_id"),
            null_uuid.label("unlinked_document_id"),
            null_uuid.label("source_document_id"),
            zero.label("stock_irr"),
            case(
                (JournalLine.side == "debit", JournalLine.amount_irr), else_=-JournalLine.amount_irr
            ).label("ledger_irr"),
        ),
        access,
        through_date,
    ).where(JournalLine.account_id.in_(select(accounts.c.account_id)))
    if branch_id is not None:
        ledger = ledger.where(line_branch() == branch_id)
    return union_all(stock, ledger).subquery()


def inventory_reconciliation(
    session: Session,
    access: CompanyAccess,
    *,
    through_date: date,
    branch_id: uuid.UUID | None = None,
    offset: int = 0,
    limit: int = 100,
) -> InventoryReconciliation:
    access.require("inventory_reconciliation", "view")
    access.require("reports", "view")
    access.require("inventory", "view")
    if branch_id is not None:
        require_branch(session, access, branch_id, allow_inactive=True)

    accounts = _inventory_accounts(access, through_date)
    event = _stock_and_ledger(access, through_date, branch_id, accounts).c
    key = (event.document_date, event.branch_id, event.journal_id, event.unlinked_document_id)
    entries = (
        select(
            *key,
            func.array_agg(event.source_document_id.distinct())
            .filter(event.source_document_id.is_not(None))
            .label("source_document_ids"),
            func.sum(event.stock_irr).label("subledger_irr"),
            func.sum(event.ledger_irr).label("ledger_irr"),
            func.sum(event.stock_irr - event.ledger_irr).label("difference_irr"),
        )
        .group_by(*key)
        .cte("inventory_reconciliation_entries")
    )
    configured = (
        select(1)
        .where(
            ChartAccountRole.company_id == access.company_id, ChartAccountRole.role == "inventory"
        )
        .exists()
    )
    data = discrepancy_page(
        session,
        entries,
        accounts,
        configured,
        order_by=("document_date", "branch_id", "journal_id", "unlinked_document_id"),
        offset=offset,
        limit=limit,
    )
    summary = data[0]

    coverage: list[CoverageLimit] = []
    if access.branch_scope != "all":
        coverage.append("branch_scope")
    if not access.can("payroll", "view"):
        coverage.append("confidential_scope")
    if not summary["configured"]:
        coverage.append("missing_inventory_account")
        status: InventoryStatus = "missing_inventory_account"
    elif summary["discrepancy_count"]:
        status = "differences"
    else:
        status = "matched" if summary["entry_count"] else "no_activity"
    return InventoryReconciliation(
        through_date=through_date,
        branch_id=branch_id,
        status=status,
        coverage_limits=tuple(coverage),
        stock_irr=money(summary["subledger_total"]),
        ledger_irr=money(summary["ledger_total"]) if summary["configured"] else None,
        difference_irr=money(summary["difference_total"]) if summary["configured"] else None,
        control_account_ids=tuple(sorted(summary["account_ids"] or ())),
        discrepancy_count=summary["discrepancy_count"] if summary["configured"] else 0,
        differences=tuple(
            StockDifference(
                document_date=item["document_date"],
                branch_id=item["branch_id"],
                journal_id=item["journal_id"],
                source_document_ids=tuple(sorted(item["source_document_ids"] or ())),
                stock_irr=money(item["subledger_irr"]),
                ledger_irr=money(item["ledger_irr"]),
                difference_irr=money(item["difference_irr"]),
            )
            for item in data
            if item["document_date"] is not None
        ),
    )
