"""Resolve a posted purchase receipt line to its original ledger entry."""

from __future__ import annotations

import uuid
from collections.abc import Mapping

from sqlalchemy import and_, select, tuple_
from sqlalchemy.orm import Session

from didban.inventory import opening
from didban.ledger.journal_inputs import Side, money
from didban.persistence.inventory_ledger_models import InventoryMovement
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion


def posted_receipt_entry(
    layer: PurchaseReceiptLayer,
    revision: JournalVersion,
    entries: Mapping[tuple[uuid.UUID, int, int], JournalLine],
    side: Side,
) -> JournalLine | None:
    """Verify the inventory debit or clearing credit sealed in receipt approval."""
    operation = revision.operation or {}
    role = "inventory" if side == "debit" else "goods_received_not_invoiced"
    mapping = operation.get("account_mappings", {}).get(role, {})
    for position, line in enumerate(operation.get("lines", ()), start=1):
        if line.get("receipt_line_id") != str(layer.receipt_line_id):
            continue
        # The receipt emits an inventory debit followed by a clearing credit for each line.
        entry_position = position * 2 - 1 if side == "debit" else position * 2
        entry = entries.get((revision.journal_id, revision.version, entry_position))
        if entry is not None and (
            entry.side == side
            and str(entry.account_id) == mapping.get("account_id")
            and entry.amount_irr == layer.value_irr
            and line.get("value_irr") == money(layer.value_irr)
            and line.get("quantity") == money(layer.quantity)
        ):
            return entry
        break
    return None


def posted_inventory_debits(
    session: Session,
    company_id: uuid.UUID,
    receipt_line_ids: set[uuid.UUID],
    *,
    warehouse_id: uuid.UUID | None = None,
    branch_id: uuid.UUID | None = None,
    include_opening: bool = False,
) -> dict[uuid.UUID, JournalLine]:
    """Load the original posted debit for the requested purchase receipt layers."""
    query = (
        select(PurchaseReceiptLayer, JournalVersion)
        .join(
            Journal,
            and_(
                Journal.company_id == PurchaseReceiptLayer.company_id,
                Journal.id == PurchaseReceiptLayer.journal_id,
                Journal.purchase_receipt_id == PurchaseReceiptLayer.receipt_id,
                Journal.posted_at.is_not(None),
            ),
        )
        .join(
            JournalVersion,
            and_(
                JournalVersion.company_id == Journal.company_id,
                JournalVersion.journal_id == Journal.id,
                JournalVersion.version == Journal.current_version,
            ),
        )
        .where(
            PurchaseReceiptLayer.company_id == company_id,
            PurchaseReceiptLayer.receipt_line_id.in_(receipt_line_ids),
        )
    )
    if warehouse_id is not None:
        query = query.where(
            PurchaseReceiptLayer.warehouse_id == warehouse_id,
            PurchaseReceiptLayer.branch_id == branch_id,
        )
    sources = session.execute(query).all()
    versions = {(revision.journal_id, revision.version) for _, revision in sources}
    debits = {
        (line.journal_id, line.version, line.position): line
        for line in session.scalars(
            select(JournalLine).where(
                JournalLine.company_id == company_id,
                tuple_(JournalLine.journal_id, JournalLine.version).in_(versions),
                JournalLine.side == "debit",
                JournalLine.is_replacement.is_(False),
            )
        )
    }
    result = {
        layer.receipt_line_id: debit
        for layer, revision in sources
        if (debit := posted_receipt_entry(layer, revision, debits, "debit")) is not None
    }
    if include_opening and (missing := receipt_line_ids - result.keys()):
        result.update(_posted_opening_debits(session, company_id, missing))
    return result


def _posted_opening_debits(
    session: Session, company_id: uuid.UUID, ids: set[uuid.UUID],
) -> dict[uuid.UUID, JournalLine]:
    movement, revision = InventoryMovement, JournalVersion
    sources = session.execute(select(movement, revision).join(
        Journal, and_(
            Journal.company_id == movement.company_id, Journal.id == movement.journal_id,
            Journal.posted_at.is_not(None),
        ),
    ).join(revision, and_(
        revision.company_id == Journal.company_id, revision.journal_id == Journal.id,
        revision.version == Journal.current_version, revision.is_opening,
    )).where(
        movement.company_id == company_id, movement.source_kind == opening.WORKFLOW,
        movement.movement_kind == "opening", movement.source_line_id.in_(ids),
    )).all()
    evidence = {}
    for move, document in sources:
        for value in opening.rows(document.operation):
            if uuid.uuid5(document.journal_id, str(value["row"])) == move.source_line_id:
                evidence[(document.journal_id, document.version, value["journal_position"])] = (
                    move, value
                )
                break
    if not evidence:
        return {}
    result = {}
    for line in session.scalars(select(JournalLine).where(
        JournalLine.company_id == company_id, JournalLine.side == "debit",
        JournalLine.is_replacement.is_(False),
        tuple_(JournalLine.journal_id, JournalLine.version, JournalLine.position).in_(evidence),
    )):
        move, value = evidence[(line.journal_id, line.version, line.position)]
        if line.amount_irr == move.value_irr and str(line.account_id) == value["account_id"]:
            result[move.source_line_id] = line
    return result
