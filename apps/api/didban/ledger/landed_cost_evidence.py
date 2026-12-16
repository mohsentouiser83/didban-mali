"""Resolve capitalized landed costs to the original posted inventory debit."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TypedDict

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.inventory.ledger import LandedCostShare
from didban.ledger.journal_inputs import money
from didban.persistence.inventory_ledger_models import InventoryLayerAdjustment
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion

_INVENTORY_DEBIT_POSITION = 2


class LandedCostEvidence(TypedDict):
    adjustment_id: str
    journal_id: str
    journal_version: int
    debit_position: int
    inventory_account_id: str
    value_irr: str


def landed_cost_evidence(share: LandedCostShare, debit: JournalLine) -> LandedCostEvidence:
    return {
        "adjustment_id": str(share.adjustment_id),
        "journal_id": str(share.journal_id),
        "journal_version": debit.version,
        "debit_position": debit.position,
        "inventory_account_id": str(debit.account_id),
        "value_irr": money(share.value_irr),
    }


def posted_landed_cost_debits(
    session: Session, company_id: uuid.UUID, adjustment_ids: set[uuid.UUID]
) -> dict[uuid.UUID, JournalLine]:
    if not adjustment_ids:
        return {}
    cost, revision, debit = InventoryLayerAdjustment, JournalVersion, JournalLine
    rows = session.execute(
        select(cost, revision, debit)
        .join_from(
            cost, Journal,
            and_(
                Journal.company_id == cost.company_id, Journal.id == cost.journal_id,
                Journal.purchase_cost_id == cost.source_document_id, Journal.posted_at.is_not(None),
            ),
        )
        .join(
            revision,
            and_(
                revision.company_id == Journal.company_id, revision.journal_id == Journal.id,
                revision.version == Journal.current_version,
            ),
        )
        .join(
            debit,
            and_(
                debit.company_id == revision.company_id, debit.journal_id == revision.journal_id,
                debit.version == revision.version, debit.position == _INVENTORY_DEBIT_POSITION,
                debit.side == "debit",
                debit.is_replacement.is_(False),
            ),
        )
        .where(cost.company_id == company_id, cost.id.in_(adjustment_ids))
    )
    entries = {}
    for adjustment, approved, entry in rows:
        evidence = approved.operation or {}
        role = evidence.get("account_mappings", {}).get("inventory_landed_cost", {})
        lines = evidence.get("lines", [])
        cap_share = money(adjustment.remaining_share_irr)
        cap_quantity = adjustment.capitalized_quantity
        if (
            cap_quantity is not None
            and str(entry.account_id) == role.get("account_id")
            and any(
                line.get("layer_id") == str(adjustment.layer_id)
                and line.get("remaining_share_irr") == cap_share
                and line.get("remaining_quantity", money(cap_quantity)) == money(cap_quantity)
                for line in lines
            )
            and entry.amount_irr == sum(Decimal(line["remaining_share_irr"]) for line in lines)
        ):
            entries[adjustment.id] = entry
    return entries
