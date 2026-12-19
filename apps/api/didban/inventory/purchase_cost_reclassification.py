"""Reclassify automatic purchase-cost journal legs into their actual branches and accounts."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError
from didban.inventory import branch_transfers, receipt_costs
from didban.inventory.purchase_cost_reclassification_evidence import WORKFLOW
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, digest, money
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import require_branch
from didban.ledger.receipt_evidence import layer_inventory_debits
from didban.persistence.inventory_ledger_models import InventoryCostLayer, InventoryMovement


def _rows(session: Session, access: CompanyAccess, cost: receipt_costs.LayerCost):
    ids = {uuid.UUID(effect["layer_id"]) for effect in cost.effects}
    return {
        layer.id: (layer, movement)
        for layer, movement in session.execute(
            select(InventoryCostLayer, InventoryMovement)
            .join(
                InventoryMovement,
                and_(
                    InventoryMovement.company_id == InventoryCostLayer.company_id,
                    InventoryMovement.id == InventoryCostLayer.movement_id,
                ),
            )
            .where(
                InventoryCostLayer.company_id == access.company_id, InventoryCostLayer.id.in_(ids)
            )
        )
    }


def _transit_clearing(
    session: Session, access: CompanyAccess, movement: InventoryMovement
) -> uuid.UUID:
    record = journals.journal_detail(session, access, movement.journal_id)
    operation = record.revision.operation or {}
    if record.journal.posted_at is None or operation.get("stage") != "dispatch":
        raise ConflictError("branch transit clearing evidence unavailable")
    return uuid.UUID(operation["clearing_account_id"])


def _clearing_path(
    session: Session,
    access: CompanyAccess,
    layers: dict,
    key: uuid.UUID,
    origin: uuid.UUID | None,
) -> tuple[tuple[uuid.UUID | None, uuid.UUID | None, uuid.UUID], ...]:
    """Follow actual transfer receipts back to the acquisition branch."""
    path = []
    seen = set()
    while True:
        if key in seen or key not in layers:
            raise ConflictError("purchase cost transfer lineage is unavailable")
        seen.add(key)
        layer, movement = layers[key]
        if layer.origin_layer_id is None:
            if layer.branch_id != origin:
                raise ConflictError("purchase cost acquisition branch changed")
            break
        if layer.origin_layer_id not in layers:
            raise ConflictError("purchase cost transfer lineage is unavailable")
        previous, dispatch = layers[layer.origin_layer_id]
        if previous.branch_id != layer.branch_id:
            if (
                movement.source_kind != "branch_transfer_receipt"
                or dispatch.source_kind != "branch_transfer_dispatch"
            ):
                raise ConflictError("purchase cost branch transfer evidence unavailable")
            path.append(
                (previous.branch_id, layer.branch_id, _transit_clearing(session, access, dispatch))
            )
        key = previous.id
    return tuple(reversed(path))


def _cost_movements(
    session: Session, access: CompanyAccess, cost: receipt_costs.LayerCost, origin: uuid.UUID | None
):
    movements = []
    layers = _rows(session, access, cost)
    debits = layer_inventory_debits(
        session, access.company_id, {key: cost.receipt_line_id for key in layers}
    )
    original = LedgerLeg.from_line(cost.debit)
    if len(layers) != len(cost.effects):
        raise ConflictError("purchase cost lineage changed")
    for effect in cost.effects:
        key = uuid.UUID(effect["layer_id"])
        layer, movement = layers[key]
        path = _clearing_path(session, access, layers, key, origin)
        amount = int(effect["remaining_share_irr"])
        if amount:
            if (
                layer.stock_state == "in_transit"
                and movement.source_kind == "branch_transfer_dispatch"
            ):
                actual = LedgerLeg(_transit_clearing(session, access, movement), None, None)
            elif key in debits:
                actual = LedgerLeg.from_line(debits[key])
            else:
                raise ConflictError("historical purchase debit evidence unavailable")
            if layer.branch_id != origin or original != actual:
                movements.append((layer.branch_id, original, actual, amount, path))
        for issue in effect["issues"]:
            amount = int(issue["amount_irr"])
            if amount and layer.branch_id != origin:
                expense = LedgerLeg.from_line(cost.expenses[issue["movement_id"]])
                movements.append((layer.branch_id, expense, expense, amount, path))
    return movements


def drafts(
    session: Session,
    access: CompanyAccess,
    costs: tuple[receipt_costs.LayerCost, ...],
    origin: uuid.UUID | None,
    day: date,
) -> tuple[DraftInput, ...]:
    # The original source journal keeps its complete, historically verified debit
    # evidence. Only reclassifications identify the actual branch or changed stock account.
    movements = []
    for cost in costs:
        movements.extend(_cost_movements(session, access, cost, origin))
    if not movements:
        return ()
    chart.lock_chart(session, access.company_id, for_posting=True)
    by_branch = defaultdict(lambda: defaultdict(int))
    clearing_accounts = {}
    for branch, original, actual, amount, path in movements:
        require_branch(session, access, branch, lock=True)
        by_branch[origin][original] -= amount
        by_branch[branch][actual] += amount
        for source_branch, target_branch, account_id in path:
            require_branch(session, access, source_branch, lock=True)
            require_branch(session, access, target_branch, lock=True)
            if account_id not in clearing_accounts:
                account = branch_transfers._clearing_account(session, access, account_id)
                clearing_accounts[account_id] = LedgerLeg(account.id, None, None)
            clearing = clearing_accounts[account_id]
            by_branch[source_branch][clearing] += amount
            by_branch[target_branch][clearing] -= amount
    output = []
    for branch, legs in sorted(by_branch.items(), key=lambda row: (row[0] != origin, str(row[0]))):
        entries = tuple(
            line
            for leg, amount in legs.items()
            if amount
            for line in leg.whole_rial_lines(abs(amount), "debit" if amount > 0 else "credit")
        )
        if entries:
            output.append(DraftInput(day, branch, "تسویه مرتبط اصلاح بهای خرید", entries))
    return tuple(output)


def prepare(
    session: Session,
    access: CompanyAccess,
    source_kind: str,
    source_id: uuid.UUID,
    plans: tuple[DraftInput, ...],
) -> list[dict]:
    records = []
    for draft in plans:
        key = digest(draft)
        operation = {
            "workflow": WORKFLOW,
            "source_kind": source_kind,
            "source_id": str(source_id),
            "draft_digest": key,
        }
        record = journals.create_controlled_draft(
            session,
            access,
            request_key=f"system:cost-reclass:{digest((operation, key))}",
            draft=draft,
            operation=operation,
        )
        records.append(
            {
                "journal_id": str(record.id),
                "version": record.version,
                "digest": record.digest,
                "draft_digest": key,
                "branch_id": str(record.revision.branch_id) if record.revision.branch_id else None,
                "entries": [
                    {
                        "account_code": line.account_code,
                        "account_title": line.account_title,
                        "side": line.side,
                        "amount_irr": money(line.amount_irr),
                    }
                    for line in record.lines
                ],
            }
        )
    return records


def verify(
    session: Session,
    access: CompanyAccess,
    source_kind: str,
    source_id: uuid.UUID,
    operation: dict,
    plans: tuple[DraftInput, ...],
) -> list[journals.JournalRecord]:
    linked = operation.get("linked_cost_journals", ())
    if [digest(draft) for draft in plans] != [row["draft_digest"] for row in linked]:
        raise ConflictError(
            "linked purchase cost changed; prepare a new review", field_name="version"
        )
    records = []
    for row in linked:
        record = journals.journal_detail(session, access, uuid.UUID(row["journal_id"]))
        saved = record.revision.operation or {}
        if (
            (record.version, record.digest) != (row["version"], row["digest"])
            or record.journal.posted_at
            or (
                saved.get("workflow"),
                saved.get("source_kind"),
                saved.get("source_id"),
                saved.get("draft_digest"),
            )
            != (WORKFLOW, source_kind, str(source_id), row["draft_digest"])
        ):
            raise ConflictError("linked purchase cost version changed", field_name="version")
        records.append(record)
    return records


def post(
    session: Session,
    access: CompanyAccess,
    source_id: uuid.UUID,
    records: list[journals.JournalRecord],
) -> None:
    for record in records:
        journals.post(
            session,
            access,
            journal_id=record.id,
            version=record.version,
            approved_digest=record.digest,
            purchase_cost_reclassification_id=source_id,
        )
