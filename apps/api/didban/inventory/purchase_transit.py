"""Recognize physical receipt of already controlled purchases, at sealed FIFO cost."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory import purchase_transit_evidence
from didban.inventory.ledger import (
    LayerConsumption,
    StockPosition,
    StockSource,
    lock_stock_items,
    plan_outbound,
    post_inbound,
    post_outbound,
)
from didban.ledger import journals
from didban.ledger.journal_inputs import DraftInput, LineInput, digest, money, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.landed_cost_evidence import posted_landed_cost_debits
from didban.ledger.receipt_evidence import posted_inventory_debits
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.trade_document_models import TradeDocumentLine
from didban.trade import receipt_posting
from didban.trade.orders import lock_current_membership


@dataclass(frozen=True, slots=True)
class ArrivalInput:
    arrival_id: uuid.UUID
    receipt_line_id: uuid.UUID
    document_date: date
    quantity: Decimal
    evidence: str


@dataclass(frozen=True, slots=True)
class ArrivalPlan:
    draft: DraftInput
    evidence: dict
    position: StockPosition
    layers: tuple[LayerConsumption, ...]


def _lock(session: Session, access: CompanyAccess, key: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.purchase.transit:{access.company_id}:{key}"},
    )


def _plan(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    receipt_id: uuid.UUID,
    value: ArrivalInput,
) -> ArrivalPlan:
    _, receipt = receipt_posting._receipt_source(session, access, order_id, receipt_id, write=True)
    record = journals.purchase_receipt_detail(session, access, receipt_id)
    if (
        record is None
        or record.journal.posted_at is None
        or not (record.revision.operation or {}).get("in_transit")
    ):
        raise ConflictError("post goods-in-transit recognition before physical receipt")
    source = session.scalar(
        select(PurchaseReceiptLayer).where(
            PurchaseReceiptLayer.company_id == access.company_id,
            PurchaseReceiptLayer.receipt_id == receipt_id,
            PurchaseReceiptLayer.receipt_line_id == value.receipt_line_id,
        )
    )
    line = session.get(TradeDocumentLine, value.receipt_line_id)
    if source is None or line is None:
        raise NotFoundError("purchase receipt line not found")
    if value.document_date < source.document_date:
        raise InvalidInputError("arrival precedes recognition", field_name="document_date")
    position = StockPosition(
        source.item_id, source.warehouse_id, source.branch_id, line.lot_id, "in_transit"
    )
    lock_stock_items(session, access.company_id, source.warehouse_id, (source.item_id,))
    (layers,) = plan_outbound(
        session,
        company_id=access.company_id,
        document_date=value.document_date,
        lines=((position, value.quantity),),
        transfer_document_id=receipt_id,
        transfer_source_line_id=value.receipt_line_id,
    )
    total = sum((layer.value_irr for layer in layers), Decimal(0))
    base = sum((layer.receipt_value_irr for layer in layers), Decimal(0))
    original = posted_inventory_debits(session, access.company_id, {source.receipt_line_id}).get(
        source.receipt_line_id
    )
    if original is None or base <= 0:
        raise ConflictError("purchase transit cost evidence unavailable")
    accounts = receipt_posting._account_mappings(session, access.company_id, in_transit=True)
    inventory = accounts["inventory"].account
    if (
        inventory.detail1_required
        or inventory.detail2_required
        or inventory.id == original.account_id
    ):
        raise InvalidInputError(
            "configure a separate inventory account without required details",
            field_name="account_mapping",
        )
    landed_debits = posted_landed_cost_debits(
        session,
        access.company_id,
        {layer.landed_cost.adjustment_id for layer in layers if layer.landed_cost is not None},
    )
    for layer in layers:
        share = layer.landed_cost
        if share is None:
            continue
        debit = landed_debits.get(share.adjustment_id)
        if (
            debit is None
            or debit.journal_id != share.journal_id
            or debit.account_id == original.account_id
        ):
            raise ConflictError(
                "a separate landed cost inventory account is required for transit delivery"
            )
    # The landed-cost balance already belongs to its separate inventory account. It
    # follows the physical FIFO layer, while the transit acquisition debit is reclassified.
    entries = [LineInput(account_id=inventory.id, side="debit", amount=money(base), unit="rial")]
    entries.extend(LedgerLeg.from_line(original).whole_rial_lines(int(base), "credit"))
    proof = required_text(value.evidence, "evidence", maximum=240)
    evidence = {
        "workflow": purchase_transit_evidence.WORKFLOW,
        "arrival_id": str(value.arrival_id),
        "receipt_id": str(receipt.id),
        "order_id": str(order_id),
        "receipt_line_id": str(source.receipt_line_id),
        "warehouse_id": str(source.warehouse_id),
        "item_id": str(source.item_id),
        "lot_id": str(line.lot_id) if line.lot_id else None,
        "branch_id": str(source.branch_id) if source.branch_id else None,
        "document_date": value.document_date.isoformat(),
        "quantity": money(value.quantity),
        "value_irr": money(total),
        **({"reclassified_irr": money(base)} if base != total else {}),
        "physical_evidence": proof,
        "inventory_account_id": str(inventory.id),
        "inventory_account_version": inventory.version,
        "receipt_journal_id": str(original.journal_id),
        "transit_account_id": str(original.account_id),
        "layers": [
            {
                "layer_id": str(layer.layer_id),
                "quantity": money(layer.quantity),
                "value_irr": money(layer.value_irr),
            }
            for layer in layers
        ],
    }
    return ArrivalPlan(
        DraftInput(
            value.document_date,
            source.branch_id,
            f"تحویل کالای در راه {receipt.id}",
            tuple(entries),
        ),
        evidence,
        position,
        layers,
    )


def _records(session: Session, access: CompanyAccess, receipt_id: uuid.UUID):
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
            JournalVersion.operation["workflow"].astext == purchase_transit_evidence.WORKFLOW,
            JournalVersion.operation["receipt_id"].astext == str(receipt_id),
        )
    )
    return query


def list_arrivals(
    session: Session, access: CompanyAccess, order_id: uuid.UUID, receipt_id: uuid.UUID
):
    access.require("purchase_transit", "view")
    receipt_posting._receipt_source(session, access, order_id, receipt_id)
    return [
        journals.journal_detail(session, access, journal.id)
        for journal, _ in session.execute(
            _records(session, access, receipt_id).order_by(Journal.created_at.desc())
        )
    ]


def _already_posted(
    session: Session, access: CompanyAccess, receipt_id: uuid.UUID, arrival_id: uuid.UUID
) -> bool:
    return (
        session.scalar(
            _records(session, access, receipt_id)
            .where(
                JournalVersion.operation["arrival_id"].astext == str(arrival_id),
                Journal.posted_at.is_not(None),
            )
            .limit(1)
        )
        is not None
    )


def prepare(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    receipt_id: uuid.UUID,
    value: ArrivalInput,
):
    access = lock_current_membership(session, access)
    access.require("purchase_transit", "create")
    _lock(session, access, receipt_id)
    if _already_posted(session, access, receipt_id, value.arrival_id):
        raise ConflictError("arrival already posted")
    plan = _plan(session, access, order_id, receipt_id, value)
    return journals.create_controlled_draft(
        session,
        access,
        request_key=f"system:purchase-transit:{digest(plan.evidence)}",
        draft=plan.draft,
        operation=plan.evidence,
    )


def post(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
    receipt_id: uuid.UUID,
    journal_id: uuid.UUID,
    version: int,
    approved_digest: str,
):
    access = lock_current_membership(session, access)
    access.require("purchase_transit", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    receipt_posting._receipt_source(session, access, order_id, receipt_id)
    _lock(session, access, receipt_id)
    record = journals.journal_detail(session, access, journal_id)
    saved = record.revision.operation or {}
    if not purchase_transit_evidence.managed(saved) or saved.get("receipt_id") != str(receipt_id):
        raise NotFoundError("purchase transit arrival not found")
    if (record.version, record.digest) != (version, approved_digest):
        raise ConflictError("journal version changed", field_name="version")
    if record.journal.posted_at is not None:
        return record
    value = ArrivalInput(
        uuid.UUID(saved["arrival_id"]),
        uuid.UUID(saved["receipt_line_id"]),
        date.fromisoformat(saved["document_date"]),
        Decimal(saved["quantity"]),
        saved["physical_evidence"],
    )
    if _already_posted(session, access, receipt_id, value.arrival_id):
        raise ConflictError("arrival already posted")
    plan = _plan(session, access, order_id, receipt_id, value)
    if plan.evidence != saved:
        raise ConflictError("arrival valuation changed; prepare a new draft", field_name="version")
    posted = journals.post(
        session,
        access,
        journal_id=journal_id,
        version=version,
        approved_digest=approved_digest,
        purchase_transit_arrival_id=value.arrival_id,
    )
    source = StockSource(
        purchase_transit_evidence.WORKFLOW,
        value.arrival_id,
        value.arrival_id,
        value.document_date,
        posted.id,
        access.actor.user_id,
    )
    outbound = post_outbound(
        session,
        company_id=access.company_id,
        kind="transfer_out",
        position=plan.position,
        source=source,
        quantity=value.quantity,
        transfer_document_id=receipt_id,
        transfer_source_kind="purchase_receipt",
        transfer_source_line_id=value.receipt_line_id,
    )
    if outbound.consumptions != plan.layers:
        raise ConflictError("purchase arrival FIFO evidence changed")
    destination = StockPosition(
        plan.position.item_id,
        plan.position.warehouse_id,
        plan.position.branch_id,
        plan.position.lot_id,
    )
    post_inbound(
        session,
        company_id=access.company_id,
        kind="transfer_in",
        position=destination,
        source=source,
        quantity=value.quantity,
        value_irr=outbound.value_irr,
        counterpart_movement_id=outbound.movement_id,
    )
    record_audit(
        session,
        access,
        event="inventory.purchase_transit_arrived",
        detail={
            "receipt_id": str(receipt_id),
            "journal_id": str(posted.id),
            "arrival_id": str(value.arrival_id),
        },
    )
    return posted
