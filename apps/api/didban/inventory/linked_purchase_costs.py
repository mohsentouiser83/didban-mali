"""Approve a documented cost correction with coordinated branch journals."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory import branch_transfers, linked_purchase_cost_evidence, receipt_costs
from didban.inventory.costing import LINKED_PURCHASE_COST_SOURCE
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, digest, required_text
from didban.ledger.journal_legs import LedgerLeg
from didban.ledger.journal_references import require_branch
from didban.ledger.receipt_evidence import layer_inventory_debits
from didban.persistence.inventory_ledger_models import InventoryCostLayer, InventoryMovement
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.trade.orders import lock_current_membership
from didban.trade.return_evidence import counterparty_leg


@dataclass(frozen=True, slots=True)
class CorrectionInput:
    correction_id: uuid.UUID
    receipt_line_id: uuid.UUID
    document_date: date
    amount_irr: int
    clearing_account_id: uuid.UUID
    reference: str
    counterparty_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class BranchPlan:
    branch_id: uuid.UUID | None
    draft: DraftInput
    costs: tuple[receipt_costs.LayerCost, ...]


@dataclass(frozen=True, slots=True)
class CorrectionPlan:
    evidence: dict
    branches: tuple[BranchPlan, ...]


def _lock(session: Session, access: CompanyAccess, correction_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.purchase.linked-cost:{access.company_id}:{correction_id}"},
    )


def _records(access: CompanyAccess):
    return (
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
            JournalVersion.operation["workflow"].astext == linked_purchase_cost_evidence.WORKFLOW,
        )
    )


def _listed(session: Session, access: CompanyAccess, correction: uuid.UUID):
    query = _records(access).where(
        JournalVersion.operation["correction_id"].astext == str(correction)
    )
    return [
        journals.journal_detail(session, access, journal.id)
        for journal, _ in session.execute(query)
    ]


def _payable(session: Session, access: CompanyAccess) -> ChartAccount:
    account = session.scalar(
        select(ChartAccount)
        .join(
            ChartAccountRole,
            and_(
                ChartAccountRole.company_id == ChartAccount.company_id,
                ChartAccountRole.account_id == ChartAccount.id,
            ),
        )
        .where(
            ChartAccount.company_id == access.company_id,
            ChartAccountRole.role == "landed_cost_payable",
        )
    )
    if (
        account is None
        or not account.is_active
        or account.level != "subsidiary"
        or (
            account.normal_balance != "credit"
            or (account.detail1_required and account.detail1_type != "counterparty")
            or (account.detail2_required and account.detail2_type != "counterparty")
        )
    ):
        raise InvalidInputError(
            "configure an applicable landed cost liability account",
            field_name="account_mapping",
        )
    return account


def _stock_legs(
    session: Session,
    access: CompanyAccess,
    receipt_line_id: uuid.UUID,
    layers: dict[uuid.UUID, tuple[InventoryCostLayer, InventoryMovement]],
) -> dict[uuid.UUID, LedgerLeg]:
    debits = layer_inventory_debits(
        session, access.company_id, {key: receipt_line_id for key in layers}
    )
    legs = {}
    for key, (layer, movement) in layers.items():
        if layer.stock_state == "in_transit" and movement.source_kind == "branch_transfer_dispatch":
            record = journals.journal_detail(session, access, movement.journal_id)
            op = record.revision.operation or {}
            if not record.journal.posted_at or op.get("stage") != "dispatch":
                raise ConflictError("branch transit clearing evidence unavailable")
            legs[key] = LedgerLeg(uuid.UUID(op["clearing_account_id"]), None, None)
        elif key in debits:
            legs[key] = LedgerLeg.from_line(debits[key])
        else:
            raise ConflictError("historical purchase debit evidence unavailable")
    return legs


def _plan(session: Session, access: CompanyAccess, value: CorrectionInput) -> CorrectionPlan:  # noqa: PLR0912, PLR0915
    if not value.amount_irr or abs(value.amount_irr) >= 10**24:
        raise InvalidInputError("enter a nonzero whole-rial correction", field_name="amount_irr")
    source = session.scalar(
        select(PurchaseReceiptLayer).where(
            PurchaseReceiptLayer.company_id == access.company_id,
            PurchaseReceiptLayer.receipt_line_id == value.receipt_line_id,
        )
    )
    if source is None:
        raise NotFoundError("purchase receipt line not found")
    origin = source.branch_id
    require_branch(session, access, origin, lock=True)
    (cost,) = receipt_costs.plan(
        session,
        access,
        day=value.document_date,
        branch_id=origin,
        shares={value.receipt_line_id: value.amount_irr},
        linked=True,
    )
    ids = {uuid.UUID(effect["layer_id"]) for effect in cost.effects}
    layers = {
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
    if layers.keys() != ids:
        raise ConflictError("purchase cost layer evidence changed")
    for branch in {layer.branch_id for layer, _ in layers.values()}:
        require_branch(session, access, branch, lock=True)
    chart.lock_chart(session, access.company_id, for_posting=True)
    clearing = branch_transfers._clearing_account(session, access, value.clearing_account_id)
    payable = _payable(session, access)
    if value.counterparty_id is not None:
        master_data.require_reference(
            session,
            access,
            record_id=value.counterparty_id,
            kind="counterparty",
            field_name="counterparty_id",
            branch_id=origin,
        )
    if (payable.detail1_required or payable.detail2_required) and value.counterparty_id is None:
        raise InvalidInputError("select the liable counterparty", field_name="counterparty_id")
    payable_leg = (
        counterparty_leg(payable, value.counterparty_id)
        if value.counterparty_id
        else LedgerLeg(payable.id, None, None)
    )
    if clearing.id == payable.id:
        raise InvalidInputError(
            "select a distinct transfer clearing account", field_name="clearing_account_id"
        )
    stock = _stock_legs(session, access, value.receipt_line_id, layers)
    allocations = defaultdict(list)
    values = defaultdict(lambda: defaultdict(int))
    for effect in cost.effects:
        key = uuid.UUID(effect["layer_id"])
        branch = layers[key][0].branch_id
        if int(effect["amount_irr"]):
            allocations[branch].append(effect)
        if int(effect["remaining_share_irr"]):
            values[branch][stock[key]] += int(effect["remaining_share_irr"])
        for issue in effect["issues"]:
            debit = cost.expenses[issue["movement_id"]]
            values[branch][LedgerLeg.from_line(debit)] += int(issue["amount_irr"])
    clearing_leg = LedgerLeg(clearing.id, None, None)
    totals = {branch: sum(legs.values()) for branch, legs in values.items()}
    if sum(totals.values()) != value.amount_irr:
        raise ConflictError("purchase cost does not reconcile to its destinations")
    external = sum(amount for branch, amount in totals.items() if branch != origin)
    values[origin][clearing_leg] += external
    values[origin][payable_leg] -= value.amount_irr
    for branch, total in totals.items():
        if branch != origin:
            values[branch][clearing_leg] -= total
    reference = required_text(value.reference, "reference", maximum=240)
    branches = []
    for branch, legs in sorted(values.items(), key=lambda row: (row[0] != origin, str(row[0]))):
        entries = tuple(
            line
            for leg, amount in legs.items()
            if amount
            for line in leg.whole_rial_lines(abs(amount), "debit" if amount > 0 else "credit")
        )
        if not entries:
            raise ConflictError("a branch correction cannot have an empty journal")
        effects = allocations[branch]
        branches.append(
            BranchPlan(
                branch,
                DraftInput(value.document_date, branch, f"اصلاح بهای خرید {reference}", entries),
                (replace(cost, effects=effects, routed=True),) if effects else (),
            )
        )
    evidence = {
        "workflow": linked_purchase_cost_evidence.WORKFLOW,
        "correction_id": str(value.correction_id),
        "receipt_line_id": str(value.receipt_line_id),
        "document_date": value.document_date.isoformat(),
        "amount_irr": str(value.amount_irr),
        "clearing_account_id": str(clearing.id),
        "clearing_account_version": clearing.version,
        "payable_account_id": str(payable.id),
        "payable_account_version": payable.version,
        "reference": reference,
        **({"counterparty_id": str(value.counterparty_id)} if value.counterparty_id else {}),
        "origin_branch_id": str(origin) if origin else None,
        "members": [
            {
                "branch_id": str(plan.branch_id) if plan.branch_id else None,
                "line_digest": digest(plan.draft),
                "entries": [
                    {
                        "account_id": str(line.account_id),
                        "side": line.side,
                        "amount_irr": line.amount,
                        **{
                            name: str(value) if value else None
                            for name, value in (
                                ("detail1_id", line.detail1_id),
                                ("detail2_id", line.detail2_id),
                                ("project_id", line.project_id),
                                ("cost_center_id", line.cost_center_id),
                                ("sales_channel_id", line.sales_channel_id),
                            )
                        },
                    }
                    for line in plan.draft.lines
                ],
                "effects": [effect for item in plan.costs for effect in item.effects],
            }
            for plan in branches
        ],
        "route": cost.effects,
    }
    return CorrectionPlan(evidence, tuple(branches))


def _drafts(session: Session, access: CompanyAccess, plan: CorrectionPlan):
    key = digest(plan.evidence)
    output = []
    for member in plan.branches:
        operation = {
            **plan.evidence,
            "plan_digest": key,
            "member_branch_id": str(member.branch_id) if member.branch_id else None,
            "purchase_costs": [{"route": cost.effects} for cost in member.costs],
        }
        output.append(
            journals.create_controlled_draft(
                session,
                access,
                request_key=f"system:linked-cost:{key}:{member.branch_id}",
                draft=member.draft,
                operation=operation,
            )
        )
    return output


def _input(op: dict) -> CorrectionInput:
    return CorrectionInput(
        uuid.UUID(op["correction_id"]),
        uuid.UUID(op["receipt_line_id"]),
        date.fromisoformat(op["document_date"]),
        int(op["amount_irr"]),
        uuid.UUID(op["clearing_account_id"]),
        op["reference"],
        uuid.UUID(op["counterparty_id"]) if op.get("counterparty_id") else None,
    )


def prepare(session: Session, access: CompanyAccess, value: CorrectionInput):
    access = lock_current_membership(session, access)
    access.require("inventory", "create")
    access.require("purchasing", "create")
    _lock(session, access, value.correction_id)
    if any(record.journal.posted_at for record in _listed(session, access, value.correction_id)):
        raise ConflictError("linked purchase cost already posted")
    return _drafts(session, access, _plan(session, access, value))


def post(
    session: Session,
    access: CompanyAccess,
    correction: uuid.UUID,
    approvals: dict[uuid.UUID, tuple[int, str]],
):
    access = lock_current_membership(session, access)
    access.require("inventory", "approve")
    access.require("purchasing", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    _lock(session, access, correction)
    records = [row for row in _listed(session, access, correction) if row.id in approvals]
    if not records or {row.id for row in records} != approvals.keys():
        raise NotFoundError("linked purchase cost review not found")
    op = records[0].revision.operation
    if any(
        (row.version, row.digest) != approvals[row.id]
        or row.revision.operation["plan_digest"] != op["plan_digest"]
        for row in records
    ):
        raise ConflictError("linked purchase cost version changed", field_name="version")
    if all(row.journal.posted_at for row in records) and len(records) == len(op["members"]):
        return records
    if any(row.journal.posted_at for row in _listed(session, access, correction)):
        raise ConflictError("linked purchase cost already posted")
    plan = _plan(session, access, _input(op))
    if digest(plan.evidence) != op["plan_digest"] or len(records) != len(plan.branches):
        raise ConflictError(
            "linked purchase cost changed; prepare a new review", field_name="version"
        )
    members = {row.revision.operation["member_branch_id"]: row for row in records}
    posted = []
    for branch in plan.branches:
        record = members[str(branch.branch_id) if branch.branch_id else None]
        saved = journals.post(
            session,
            access,
            journal_id=record.id,
            version=record.version,
            approved_digest=record.digest,
            linked_purchase_cost_id=correction,
        )
        receipt_costs.apply(
            session,
            access,
            LINKED_PURCHASE_COST_SOURCE,
            correction,
            saved.journal,
            branch.draft.document_date,
            branch.costs,
        )
        posted.append(saved)
    record_audit(
        session,
        access,
        event="inventory.linked_purchase_cost_posted",
        detail={"correction_id": str(correction), "journal_ids": [str(row.id) for row in posted]},
    )
    return posted


def list_corrections(session: Session, access: CompanyAccess, limit: int, offset: int):
    access.require("inventory", "view")
    access.require("journals", "view")
    access.require("purchasing", "view")
    plan_key = JournalVersion.operation["plan_digest"].astext
    groups = select(plan_key.label("plan_key"), func.max(Journal.created_at).label("created_at"))
    groups = (
        groups.join_from(
            Journal,
            JournalVersion,
            and_(
                JournalVersion.company_id == Journal.company_id,
                JournalVersion.journal_id == Journal.id,
                JournalVersion.version == Journal.current_version,
            ),
        )
        .where(
            Journal.company_id == access.company_id,
            JournalVersion.operation["workflow"].astext == linked_purchase_cost_evidence.WORKFLOW,
        )
        .group_by(plan_key)
        .order_by(func.max(Journal.created_at).desc(), plan_key)
        .limit(limit)
        .offset(offset)
    )
    if access.branch_scope != "all" and not access.actor.is_installation_admin:
        groups = groups.having(func.bool_and(JournalVersion.branch_id.in_(access.branch_ids)))
    keys = [key for key, _ in session.execute(groups)]
    rows = session.execute(
        _records(access).where(plan_key.in_(keys)).order_by(Journal.created_at.desc(), Journal.id)
    )
    return [journals.journal_detail(session, access, journal.id) for journal, _ in rows]
