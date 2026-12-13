"""Resolve a posted purchase receipt line to its original ledger entry."""

from __future__ import annotations

import uuid
from collections.abc import Mapping

from didban.ledger.journal_inputs import Side, money
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import JournalLine, JournalVersion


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
