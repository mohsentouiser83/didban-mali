"""Standalone promotional gifts, valued by FIFO and posted after exact approval."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory import promotional_evidence
from didban.inventory.branch_transfers import inventory_cost_legs
from didban.inventory.ledger import (
    LayerConsumption,
    StockPosition,
    StockSource,
    lock_stock_items,
    plan_outbound,
    post_outbound,
)
from didban.inventory.reservations import unreserved_quantity
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, digest, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import require_branch
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.trade.documents import get_active_warehouse
from didban.trade.orders import lock_current_membership


@dataclass(frozen=True, slots=True)
class IssueInput:
    issue_id: uuid.UUID
    warehouse_id: uuid.UUID
    item_id: uuid.UUID
    lot_id: uuid.UUID | None
    document_date: date
    quantity: Decimal
    expense_account_id: uuid.UUID
    reference: str


@dataclass(frozen=True, slots=True)
class IssuePlan:
    draft: DraftInput
    evidence: dict
    position: StockPosition
    layers: tuple[LayerConsumption, ...]


def _records(access: CompanyAccess):
    query = (
        select(Journal, JournalVersion)
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == Journal.company_id,
                JournalVersion.journal_id == Journal.id,
                JournalVersion.version == Journal.current_version,
            ),
        )
        .where(
            Journal.company_id == access.company_id,
            JournalVersion.operation["workflow"].astext == promotional_evidence.WORKFLOW,
        )
    )
    if access.branch_scope != "all":
        query = query.where(JournalVersion.branch_id.in_(access.branch_ids))
    return query.order_by(Journal.created_at.desc(), Journal.id)


def _lock(session: Session, access: CompanyAccess, issue_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {
            "key": f"didban.inventory.promotion:{access.company_id}:{issue_id}",
        },
    )


def _posted(session: Session, access: CompanyAccess, issue_id: uuid.UUID) -> bool:
    return (
        session.scalar(
            _records(access)
            .where(
                JournalVersion.operation["issue_id"].astext == str(issue_id),
                Journal.posted_at.is_not(None),
            )
            .limit(1)
        )
        is not None
    )


def list_issues(session: Session, access: CompanyAccess, limit: int, offset: int):
    access.require("stock_promotions", "view")
    access.require("journals", "view")
    return [
        journals.journal_detail(session, access, journal.id)
        for journal, _ in session.execute(_records(access).limit(limit).offset(offset))
    ]


def _plan(session: Session, access: CompanyAccess, value: IssueInput) -> IssuePlan:
    warehouse = get_active_warehouse(session, access, value.warehouse_id)
    require_branch(session, access, warehouse.branch_id, lock=True)
    master_data.require_reference(
        session, access, record_id=value.item_id, kind="item", field_name="item_id"
    )
    position = StockPosition(value.item_id, warehouse.id, warehouse.branch_id, value.lot_id)
    lock_stock_items(session, access.company_id, warehouse.id, (value.item_id,))
    if value.quantity > unreserved_quantity(session, access.company_id, position):
        raise ConflictError("insufficient unreserved stock", field_name="quantity")
    (layers,) = plan_outbound(
        session,
        company_id=access.company_id,
        document_date=value.document_date,
        lines=((position, value.quantity),),
    )
    chart.lock_chart(session, access.company_id, for_posting=True)
    expense = session.scalar(
        select(ChartAccount)
        .where(
            ChartAccount.company_id == access.company_id,
            ChartAccount.id == value.expense_account_id,
        )
        .execution_options(populate_existing=True)
    )
    if (
        expense is None
        or not expense.is_active
        or expense.level != "subsidiary"
        or expense.normal_balance != "debit"
        or not expense.code.startswith("801")
        or expense.detail1_required
        or expense.detail2_required
    ):
        raise InvalidInputError(
            "select an active advertising expense account", field_name="expense_account_id"
        )
    if (
        session.scalar(
            select(ChartAccountRole.role)
            .where(
                ChartAccountRole.company_id == access.company_id,
                ChartAccountRole.account_id == expense.id,
            )
            .limit(1)
        )
        is not None
    ):
        raise InvalidInputError(
            "select a dedicated advertising expense account", field_name="expense_account_id"
        )
    costs = inventory_cost_legs(session, access, layers)
    amount = sum(costs.values())
    if amount <= 0 or any(leg.account_id == expense.id for leg in costs):
        raise ConflictError("promotional issue requires positive documented carrying cost")
    entries = LedgerLeg(expense.id, None, None).whole_rial_lines(amount, "debit")
    for leg, cost in costs.items():
        entries.extend(leg.whole_rial_lines(cost, "credit"))
    reference = required_text(value.reference, "reference", maximum=240)
    evidence = {
        "workflow": promotional_evidence.WORKFLOW,
        "issue_id": str(value.issue_id),
        "warehouse_id": str(warehouse.id),
        "branch_id": str(warehouse.branch_id) if warehouse.branch_id else None,
        "item_id": str(value.item_id),
        "lot_id": str(value.lot_id) if value.lot_id else None,
        "document_date": value.document_date.isoformat(),
        "quantity": money(value.quantity),
        "expense_account_id": str(expense.id),
        "expense_account_version": expense.version,
        "reference": reference,
        "value_irr": str(amount),
        "layers": [
            {
                "layer_id": str(layer.layer_id),
                "quantity": money(layer.quantity),
                "value_irr": money(layer.value_irr),
            }
            for layer in layers
        ],
    }
    return IssuePlan(
        DraftInput(
            value.document_date,
            warehouse.branch_id,
            f"خروج کالای تبلیغاتی {reference}",
            tuple(entries),
        ),
        evidence,
        position,
        layers,
    )


def prepare(session: Session, access: CompanyAccess, value: IssueInput) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("stock_promotions", "create")
    _lock(session, access, value.issue_id)
    if _posted(session, access, value.issue_id):
        raise ConflictError("promotional issue already posted")
    plan = _plan(session, access, value)
    return journals.create_controlled_draft(
        session,
        access,
        request_key=f"system:promotion:{digest(plan.evidence)}",
        draft=plan.draft,
        operation=plan.evidence,
    )


def post(
    session: Session,
    access: CompanyAccess,
    journal_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("stock_promotions", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    record = journals.journal_detail(session, access, journal_id)
    saved = record.revision.operation or {}
    if not promotional_evidence.managed(saved):
        raise NotFoundError("promotional issue not found")
    value = IssueInput(
        uuid.UUID(saved["issue_id"]),
        uuid.UUID(saved["warehouse_id"]),
        uuid.UUID(saved["item_id"]),
        uuid.UUID(saved["lot_id"]) if saved["lot_id"] else None,
        date.fromisoformat(saved["document_date"]),
        Decimal(saved["quantity"]),
        uuid.UUID(saved["expense_account_id"]),
        saved["reference"],
    )
    _lock(session, access, value.issue_id)
    record = journals.journal_detail(session, access, journal_id)
    if (record.version, record.digest) != (version, approved_digest):
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return record
    if _posted(session, access, value.issue_id):
        raise ConflictError("promotional issue already posted")
    plan = _plan(session, access, value)
    if plan.evidence != saved:
        raise ConflictError(
            "promotional stock valuation changed; prepare a new draft", field_name="version"
        )
    posted = journals.post(
        session,
        access,
        journal_id=journal_id,
        version=version,
        approved_digest=approved_digest,
        promotional_issue_id=value.issue_id,
    )
    movement = post_outbound(
        session,
        company_id=access.company_id,
        kind="adjustment_out",
        position=plan.position,
        quantity=value.quantity,
        source=StockSource(
            "promotional_issue",
            value.issue_id,
            value.issue_id,
            value.document_date,
            posted.id,
            access.actor.user_id,
        ),
    )
    if movement.consumptions != plan.layers or money(movement.value_irr) != saved["value_irr"]:
        raise ConflictError("promotional FIFO evidence changed")
    record_audit(
        session,
        access,
        event="inventory.promotional_issue_posted",
        detail={"issue_id": str(value.issue_id), "journal_id": str(posted.id)},
    )
    session.flush()
    return posted
