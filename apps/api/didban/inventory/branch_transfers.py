"""Cross-branch stock dispatch and receipt with exact-version clearing-account journals."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import Select, and_, func, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory import branch_transfer_evidence
from didban.inventory.costing import PURCHASE_COST_SOURCES
from didban.inventory.ledger import (
    LayerConsumption,
    StockPosition,
    StockSource,
    lock_stock_items,
    plan_outbound,
    post_inbound,
    post_outbound,
    reject_later_issue,
)
from didban.inventory.reservations import unreserved_quantity
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, digest, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import require_branch
from didban.ledger.landed_cost_evidence import posted_landed_cost_debits
from didban.ledger.receipt_evidence import layer_inventory_debits
from didban.persistence.inventory_ledger_models import (
    InventoryCostLayer,
    InventoryLayerAdjustment,
    InventoryMovement,
)
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.trade.documents import get_active_warehouse
from didban.trade.orders import lock_current_membership

Stage = Literal["dispatch", "receipt", "loss"]


@dataclass(frozen=True, slots=True)
class TransferInput:
    transfer_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    item_id: uuid.UUID
    quantity: Decimal
    lot_id: uuid.UUID | None
    document_date: date
    clearing_account_id: uuid.UUID
    reference: str


@dataclass(frozen=True, slots=True)
class TransferPlan:
    draft: DraftInput
    evidence: dict[str, object]
    source: StockPosition
    destination: StockPosition
    layers: tuple[LayerConsumption, ...]


def _lock(session: Session, company: uuid.UUID, transfer_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.inventory.branch-transfer:{company}:{transfer_id}"},
    )


def _records(
    session: Session, access: CompanyAccess, transfer_id: uuid.UUID | None = None
) -> Select:
    revision = JournalVersion
    query = (
        select(Journal, revision)
        .join(
            revision,
            and_(
                revision.company_id == Journal.company_id,
                revision.journal_id == Journal.id,
                revision.version == Journal.current_version,
            ),
        )
        .where(
            Journal.company_id == access.company_id,
            revision.operation["workflow"].astext == branch_transfer_evidence.WORKFLOW,
        )
    )
    if transfer_id is not None:
        query = query.where(revision.operation["transfer_id"].astext == str(transfer_id))
    if access.branch_scope != "all":
        branches = [str(branch) for branch in access.branch_ids]
        query = query.where(
            revision.operation["source_branch_id"].astext.in_(branches),
            revision.operation["destination_branch_id"].astext.in_(branches),
        )
    return query.order_by(Journal.created_at.desc(), Journal.id)


def list_transfers(
    session: Session, access: CompanyAccess, limit: int, offset: int,
    transfer_id: uuid.UUID | None = None,
    posted_only: bool = False,
) -> list[tuple[journals.JournalRecord, dict]]:
    access.require("stock_transfers", "view")
    access.require("journals", "view")
    query = _records(session, access, transfer_id)
    if posted_only:
        query = query.where(Journal.posted_at.is_not(None))
    rows = session.execute(query.limit(limit).offset(offset)).all()
    return [
        (journals.journal_detail(session, access, row.id), revision.operation)
        for row, revision in rows
    ]


def _scope(
    session: Session, access: CompanyAccess, value: TransferInput
) -> tuple[StockPosition, StockPosition, StockPosition]:
    source, destination = (
        get_active_warehouse(session, access, warehouse)
        for warehouse in (value.source_warehouse_id, value.destination_warehouse_id)
    )
    if (
        source.branch_id is None
        or destination.branch_id is None
        or source.branch_id == destination.branch_id
    ):
        raise InvalidInputError(
            "select warehouses in two different branches", field_name="destination_warehouse_id"
        )
    master_data.require_reference(
        session, access, record_id=value.item_id, kind="item", field_name="item_id"
    )
    require_branch(session, access, source.branch_id, lock=True)
    require_branch(session, access, destination.branch_id, lock=True)
    for warehouse in sorted((source.id, destination.id)):
        lock_stock_items(session, access.company_id, warehouse, (value.item_id,))
    available = StockPosition(value.item_id, source.id, source.branch_id, value.lot_id)
    transit = StockPosition(
        value.item_id, destination.id, source.branch_id, value.lot_id, "in_transit"
    )
    received = StockPosition(value.item_id, destination.id, destination.branch_id, value.lot_id)
    return available, transit, received


def _clearing_account(
    session: Session, access: CompanyAccess, account_id: uuid.UUID
) -> ChartAccount:
    chart.lock_chart(session, access.company_id, for_posting=True)
    account = session.scalar(
        select(ChartAccount)
        .where(
            ChartAccount.company_id == access.company_id,
            ChartAccount.id == account_id,
        )
        .execution_options(populate_existing=True)
    )
    if (
        account is None
        or not account.is_active
        or account.level != "subsidiary"
        or account.normal_balance != "debit"
        or not account.code.startswith("1")
        or account.detail1_required
        or account.detail2_required
    ):
        raise InvalidInputError(
            "select a dedicated transfer clearing asset account", field_name="clearing_account_id"
        )
    if (
        session.scalar(
            select(ChartAccountRole.role)
            .where(
                ChartAccountRole.company_id == access.company_id,
                ChartAccountRole.account_id == account.id,
            )
            .limit(1)
        )
        is not None
    ):
        raise InvalidInputError(
            "select an account dedicated to branch transfers", field_name="clearing_account_id"
        )
    return account


def _material(
    value: TransferInput, source: StockPosition, destination: StockPosition
) -> dict[str, object]:
    return {
        "workflow": branch_transfer_evidence.WORKFLOW,
        "transfer_id": str(value.transfer_id),
        "source_warehouse_id": str(value.source_warehouse_id),
        "destination_warehouse_id": str(value.destination_warehouse_id),
        "source_branch_id": str(source.branch_id),
        "destination_branch_id": str(destination.branch_id),
        "item_id": str(value.item_id),
        "lot_id": str(value.lot_id) if value.lot_id else None,
        "quantity": money(value.quantity),
        "reference": required_text(value.reference, "reference", maximum=120),
        "clearing_account_id": str(value.clearing_account_id),
        "dispatch_date": value.document_date.isoformat(),
    }


def inventory_cost_legs(
    session: Session, access: CompanyAccess, layers: tuple[LayerConsumption, ...]
) -> dict[LedgerLeg, int]:
    inventory = layer_inventory_debits(
        session, access.company_id, {layer.layer_id: layer.source_line_id for layer in layers}
    )
    landed = posted_landed_cost_debits(
        session,
        access.company_id,
        {layer.landed_cost.adjustment_id for layer in layers if layer.landed_cost is not None},
    )
    values: dict[LedgerLeg, int] = defaultdict(int)
    for layer in layers:
        debit = inventory.get(layer.layer_id)
        if debit is None:
            raise ConflictError("historical inventory debit evidence unavailable")
        values[LedgerLeg.from_line(debit)] += int(layer.receipt_value_irr)
        if layer.landed_cost is not None:
            share = layer.landed_cost
            entry = landed.get(share.adjustment_id)
            if entry is None or entry.journal_id != share.journal_id:
                raise ConflictError("historical landed cost debit evidence unavailable")
            values[LedgerLeg.from_line(entry)] += int(share.value_irr)
    return values


def _layer_evidence(layers: tuple[LayerConsumption, ...]) -> list[dict[str, str]]:
    return [
        {
            "layer_id": str(layer.layer_id),
            "quantity": money(layer.quantity),
            "value_irr": money(layer.value_irr),
        }
        for layer in layers
    ]


def _dispatch_plan(session: Session, access: CompanyAccess, value: TransferInput) -> TransferPlan:
    source, transit, destination = _scope(session, access, value)
    if value.quantity > unreserved_quantity(session, access.company_id, source):
        raise ConflictError("insufficient unreserved stock", field_name="quantity")
    (layers,) = plan_outbound(
        session,
        company_id=access.company_id,
        document_date=value.document_date,
        lines=((source, value.quantity),),
    )
    reject_later_issue(session, access.company_id, transit, value.document_date)
    legs = inventory_cost_legs(session, access, layers)
    clearing = _clearing_account(session, access, value.clearing_account_id)
    amount = sum(legs.values())
    if amount <= 0 or any(leg.account_id == clearing.id for leg in legs):
        raise ConflictError(
            "transfer requires supported positive cost and a distinct clearing account"
        )
    entries = LedgerLeg(clearing.id, None, None).whole_rial_lines(amount, "debit")
    for leg, cost in legs.items():
        entries.extend(leg.whole_rial_lines(cost, "credit"))
    evidence = {
        **_material(value, source, destination),
        "stage": "dispatch",
        "value_irr": str(amount),
        "clearing_account_version": clearing.version,
        "layers": _layer_evidence(layers),
    }
    return TransferPlan(
        DraftInput(
            value.document_date,
            source.branch_id,
            f"ارسال بین شعب {value.reference}",
            tuple(entries),
        ),
        evidence,
        source,
        transit,
        layers,
    )


def _input(evidence: dict) -> TransferInput:
    return TransferInput(
        uuid.UUID(evidence["transfer_id"]),
        uuid.UUID(evidence["source_warehouse_id"]),
        uuid.UUID(evidence["destination_warehouse_id"]),
        uuid.UUID(evidence["item_id"]),
        Decimal(evidence.get("dispatched_quantity", evidence["quantity"])),
        uuid.UUID(evidence["lot_id"]) if evidence["lot_id"] else None,
        date.fromisoformat(evidence["dispatch_date"]),
        uuid.UUID(evidence["clearing_account_id"]),
        evidence["reference"],
    )


def _loss_account(
    session: Session, access: CompanyAccess, account_id: uuid.UUID | None
) -> ChartAccount:
    account = session.scalar(
        select(ChartAccount)
        .where(
            ChartAccount.company_id == access.company_id,
            ChartAccount.id == account_id,
        )
        .execution_options(populate_existing=True)
    )
    if (
        account is None
        or not account.is_active
        or account.level != "subsidiary"
        or account.normal_balance not in ("debit", "either")
        or not account.code.startswith(("7", "8"))
        or account.detail1_required
        or account.detail2_required
    ):
        raise InvalidInputError(
            "select an active shortage expense account", field_name="expense_account_id"
        )
    return account


def _remaining(
    session: Session, access: CompanyAccess, dispatch: journals.JournalRecord, stage: Stage
) -> tuple[Decimal, int]:
    saved = dispatch.revision.operation or {}
    value = _input(saved)
    completed = [
        revision.operation
        for _, revision in session.execute(
            _records(session, access, value.transfer_id).where(Journal.posted_at.is_not(None))
        )
        if revision.operation["stage"] != "dispatch"
    ]
    if any(row["stage"] == stage or row["stage"] == "loss" for row in completed):
        raise ConflictError("this branch receipt or loss is already posted")
    adjustment, layer, movement = InventoryLayerAdjustment, InventoryCostLayer, InventoryMovement
    corrected = session.scalar(
        select(func.coalesce(func.sum(adjustment.remaining_share_irr), 0))
        .join(
            layer, and_(layer.company_id == adjustment.company_id, layer.id == adjustment.layer_id)
        )
        .join(
            movement,
            and_(movement.company_id == layer.company_id, movement.id == layer.movement_id),
        )
        .where(
            adjustment.company_id == access.company_id,
            adjustment.source_kind.in_(PURCHASE_COST_SOURCES),
            movement.source_kind == "branch_transfer_dispatch",
            movement.direction == "in",
            movement.source_document_id == value.transfer_id,
        )
    )
    return (
        value.quantity - sum(Decimal(row["quantity"]) for row in completed),
        int(saved["value_irr"]) + int(corrected) - sum(int(row["value_irr"]) for row in completed),
    )


def _arrival_plan(
    session: Session,
    access: CompanyAccess,
    dispatch: journals.JournalRecord,
    day: date,
    *,
    stage: Stage,
    quantity: Decimal | None = None,
    reason: str | None = None,
    expense_account_id: uuid.UUID | None = None,
) -> TransferPlan:
    saved = dispatch.revision.operation or {}
    if (
        not branch_transfer_evidence.managed(saved)
        or saved.get("stage") != "dispatch"
        or dispatch.journal.posted_at is None
    ):
        raise ConflictError("a posted branch dispatch is required")
    value = _input(saved)
    source, transit, destination = _scope(session, access, value)
    if (
        day < value.document_date
        or saved["source_branch_id"] != str(source.branch_id)
        or saved["destination_branch_id"] != str(destination.branch_id)
    ):
        raise ConflictError("transfer date or warehouse branch changed", field_name="document_date")
    remaining, remaining_value = _remaining(session, access, dispatch, stage)
    if remaining <= 0:
        raise ConflictError("no branch transfer stock remains in transit", field_name="quantity")
    actual = remaining if quantity is None else quantity
    if not 0 < actual <= remaining or (stage == "loss" and actual != remaining):
        raise InvalidInputError("quantity must fit the remaining transfer", field_name="quantity")
    (all_layers,) = plan_outbound(
        session,
        company_id=access.company_id,
        document_date=day,
        lines=((transit, remaining),),
        transfer_document_id=value.transfer_id,
    )
    if sum(int(layer.value_irr) for layer in all_layers) != remaining_value:
        raise ConflictError(
            "in-transit carrying cost changed; review its linked accounting evidence"
        )
    (layers,) = plan_outbound(
        session,
        company_id=access.company_id,
        document_date=day,
        lines=((transit, actual),),
        transfer_document_id=value.transfer_id,
    )
    amount = sum(int(layer.value_irr) for layer in layers)
    if amount <= 0:
        raise ConflictError("transfer requires supported positive cost")
    clearing = _clearing_account(session, access, value.clearing_account_id)
    entries = LedgerLeg(clearing.id, None, None).whole_rial_lines(amount, "credit")
    evidence = {
        **_material(value, source, destination),
        "stage": stage,
        "quantity": money(actual),
        "dispatched_quantity": money(value.quantity),
        "value_irr": str(amount),
        "dispatch_value_irr": saved["value_irr"],
        "dispatch_journal_id": str(dispatch.id),
        "dispatch_digest": dispatch.digest,
        "receipt_date": day.isoformat(),
        "clearing_account_version": clearing.version,
        "layers": _layer_evidence(layers),
    }
    if stage == "receipt":
        reject_later_issue(session, access.company_id, destination, day)
        for leg, cost in inventory_cost_legs(session, access, layers).items():
            entries.extend(leg.whole_rial_lines(cost, "debit"))
        branch, label = destination.branch_id, "دریافت بین شعب"
    else:
        expense = _loss_account(session, access, expense_account_id)
        evidence.update(
            {
                "reason": required_text(reason or "", "reason", maximum=500),
                "expense_account_id": str(expense.id),
                "expense_account_version": expense.version,
            }
        )
        entries.extend(LedgerLeg(expense.id, None, None).whole_rial_lines(amount, "debit"))
        branch, label = source.branch_id, "کسری انتقال بین شعب"
    return TransferPlan(
        DraftInput(day, branch, f"{label} {value.reference}", tuple(entries)),
        evidence,
        transit,
        destination,
        layers,
    )


def _prepare(session: Session, access: CompanyAccess, plan: TransferPlan) -> journals.JournalRecord:
    material = plan.evidence
    return journals.create_controlled_draft(
        session,
        access,
        request_key=f"system:branch-stock:{digest(material)}",
        draft=plan.draft,
        operation=material,
    )


def prepare_dispatch(
    session: Session, access: CompanyAccess, value: TransferInput
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("stock_transfers", "create")
    _lock(session, access.company_id, value.transfer_id)
    if session.scalar(
        _records(session, access, value.transfer_id).where(Journal.posted_at.is_not(None)).limit(1)
    ):
        raise ConflictError("branch transfer is already dispatched")
    return _prepare(session, access, _dispatch_plan(session, access, value))


def prepare_receipt(
    session: Session,
    access: CompanyAccess,
    dispatch_id: uuid.UUID,
    day: date,
    quantity: Decimal | None = None,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("stock_transfers", "create")
    dispatch = journals.journal_detail(session, access, dispatch_id)
    evidence = dispatch.revision.operation or {}
    if not branch_transfer_evidence.managed(evidence):
        raise NotFoundError("branch transfer not found")
    _lock(session, access.company_id, uuid.UUID(evidence["transfer_id"]))
    return _prepare(
        session,
        access,
        _arrival_plan(session, access, dispatch, day, stage="receipt", quantity=quantity),
    )


def prepare_loss(
    session: Session,
    access: CompanyAccess,
    dispatch_id: uuid.UUID,
    day: date,
    reason: str,
    expense_account_id: uuid.UUID,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("stock_transfers", "create")
    dispatch = journals.journal_detail(session, access, dispatch_id)
    evidence = dispatch.revision.operation or {}
    if not branch_transfer_evidence.managed(evidence):
        raise NotFoundError("branch transfer not found")
    _lock(session, access.company_id, uuid.UUID(evidence["transfer_id"]))
    return _prepare(
        session,
        access,
        _arrival_plan(
            session,
            access,
            dispatch,
            day,
            stage="loss",
            reason=reason,
            expense_account_id=expense_account_id,
        ),
    )


def post(
    session: Session,
    access: CompanyAccess,
    journal_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> journals.JournalRecord:
    access = lock_current_membership(session, access)
    access.require("stock_transfers", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    record = journals.journal_detail(session, access, journal_id)
    saved = record.revision.operation or {}
    if not branch_transfer_evidence.managed(saved):
        raise NotFoundError("branch transfer journal not found")
    value = _input(saved)
    _lock(session, access.company_id, value.transfer_id)
    _scope(session, access, value)
    record = journals.journal_detail(session, access, journal_id)
    if (record.version, record.digest) != (version, approved_digest):
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return record
    if saved["stage"] == "dispatch":
        if session.scalar(
            _records(session, access, value.transfer_id)
            .where(Journal.posted_at.is_not(None))
            .limit(1)
        ):
            raise ConflictError("branch transfer is already dispatched")
        plan = _dispatch_plan(session, access, value)
    else:
        dispatch = journals.journal_detail(session, access, uuid.UUID(saved["dispatch_journal_id"]))
        plan = _arrival_plan(
            session,
            access,
            dispatch,
            date.fromisoformat(saved["receipt_date"]),
            stage=saved["stage"],
            quantity=Decimal(saved["quantity"]),
            reason=saved.get("reason"),
            expense_account_id=uuid.UUID(saved["expense_account_id"])
            if saved.get("expense_account_id")
            else None,
        )
    if plan.evidence != saved:
        raise ConflictError(
            "branch stock valuation changed; prepare a new draft", field_name="version"
        )
    posted = journals.post(
        session,
        access,
        journal_id=journal_id,
        version=version,
        approved_digest=approved_digest,
        branch_transfer_id=value.transfer_id,
    )
    source = StockSource(
        f"branch_transfer_{saved['stage']}",
        value.transfer_id,
        value.transfer_id,
        plan.draft.document_date,
        posted.id,
        access.actor.user_id,
    )
    outbound = post_outbound(
        session,
        company_id=access.company_id,
        kind="adjustment_out" if saved["stage"] == "loss" else "transfer_out",
        position=plan.source,
        source=source,
        quantity=Decimal(saved["quantity"]),
        transfer_document_id=value.transfer_id if saved["stage"] != "dispatch" else None,
    )
    if outbound.consumptions != plan.layers or money(outbound.value_irr) != saved["value_irr"]:
        raise ConflictError("branch transfer FIFO evidence changed")
    if saved["stage"] != "loss":
        post_inbound(
            session,
            company_id=access.company_id,
            kind="transfer_in",
            position=plan.destination,
            source=source,
            quantity=Decimal(saved["quantity"]),
            value_irr=outbound.value_irr,
            counterpart_movement_id=outbound.movement_id,
        )
    record_audit(
        session,
        access,
        event=f"inventory.branch_transfer_{saved['stage']}_posted",
        detail={"transfer_id": str(value.transfer_id), "journal_id": str(posted.id)},
    )
    session.flush()
    return posted
