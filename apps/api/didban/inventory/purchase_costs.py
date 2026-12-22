"""D38 purchase-cost document workflow for freight and other landed costs."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Final, Literal, TypedDict, cast

from sqlalchemy import or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory.costing import (
    Basis,
    CostAllocation,
    CostTarget,
    apply_allocations,
    plan_allocations,
)
from didban.inventory.ledger import lock_stock_items
from didban.ledger import chart, journals
from didban.ledger.journal_inputs import DraftInput, LineInput, Side, digest, money, required_text
from didban.ledger.journal_references import branch_visible, require_branch
from didban.persistence.inventory_ledger_models import (
    InventoryCostLayer,
    InventoryMovement,
    PurchaseCostDocument,
    PurchaseCostLine,
)
from didban.persistence.models import ChartAccount, ChartAccountRole
from didban.persistence.trade_document_models import (
    TradeDocument,
    TradeDocumentLine,
    TradeDocumentMatch,
)
from didban.trade import documents
from didban.trade.orders import lock_current_membership

MAX_REFERENCE: Final = 120
MAX_EVIDENCE: Final = 240
VALUE_PATTERN: Final = r"^[0-9]{1,24}$"

_POLICY = {
    "decision": "D38",
    "reference": "docs/financial-rules.md#purchase-to-payment",
    "summary": (
        "Allocate freight, insurance, customs and other eligible purchase costs "
        "by value, quantity or weight."
    ),
}


@dataclass(frozen=True, slots=True)
class CostInput:
    cost_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID | None
    basis: Basis
    amount_irr: str
    reference: str
    request_key: str
    source_document_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class CostLineInput:
    receipt_line_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class PreparationInput:
    version: int | None
    evidence: str
    lines: tuple[CostLineInput, ...]


class _Operation(TypedDict):
    policy: dict[str, object]
    source: dict[str, str | None]
    evidence: str
    basis: str
    amount_irr: str
    account_mappings: dict[str, dict[str, int | str]]
    lines: list[dict[str, str]]


@dataclass(frozen=True, slots=True)
class CostRecord:
    id: uuid.UUID
    cost_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID | None
    basis: Basis
    amount_irr: str
    reference: str
    status: Literal["unprepared", "draft", "posted"]
    journal_id: uuid.UUID | None
    journal_number: str | None
    version: int | None
    digest: str | None
    evidence: str | None
    lines: list[dict[str, str]]
    posted_at: datetime | None
    created_at: datetime
    source_document_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class _Mapping:
    account: ChartAccount
    version: int


_ROLES: Final[dict[str, Side]] = {
    "inventory_landed_cost": "debit",
    "landed_cost_payable": "credit",
    "cogs": "debit",
}


def _scoped(session: Session, access: CompanyAccess, cost_id: uuid.UUID) -> PurchaseCostDocument:
    row = session.scalar(
        select(PurchaseCostDocument).where(
            PurchaseCostDocument.company_id == access.company_id,
            PurchaseCostDocument.id == cost_id,
        )
    )
    if row is None or not branch_visible(access, row.branch_id):
        raise NotFoundError("purchase cost document not found")
    return row


def _source(cost: PurchaseCostDocument) -> dict[str, str | None]:
    return {
        "purchase_cost_id": str(cost.id),
        "cost_date": cost.cost_date.isoformat(),
        "branch_id": str(cost.branch_id) if cost.branch_id else None,
        "basis": cost.basis,
        "amount_irr": money(cost.amount_irr),
        "reference": cost.reference,
        **({"source_document_id": str(cost.source_document_id)} if cost.source_document_id else {}),
    }


def _mappings(session: Session, company_id: uuid.UUID) -> dict[str, _Mapping]:
    chart.lock_chart(session, company_id, for_posting=True)
    rows = session.execute(
        select(ChartAccountRole, ChartAccount)
        .join(
            ChartAccount,
            (ChartAccount.company_id == ChartAccountRole.company_id)
            & (ChartAccount.id == ChartAccountRole.account_id),
        )
        .where(
            ChartAccountRole.company_id == company_id,
            ChartAccountRole.role.in_(_ROLES),
        )
        .with_for_update(of=ChartAccountRole, read=True)
        .execution_options(populate_existing=True)
    ).all()
    mappings = {mapping.role: _Mapping(account, mapping.version) for mapping, account in rows}
    if mappings.keys() != _ROLES.keys():
        raise InvalidInputError(
            "configure the landed cost chart roles", field_name="account_mapping"
        )
    for role, side in _ROLES.items():
        account = mappings[role].account
        if not account.is_active or account.level != "subsidiary" or account.normal_balance != side:
            raise InvalidInputError(
                "landed cost roles require active subsidiary accounts", field_name="account_mapping"
            )
    return mappings


def _mapping_evidence(mappings: dict[str, _Mapping]) -> dict[str, dict[str, int | str]]:
    return {
        role: {
            "account_id": str(mapping.account.id),
            "account_version": mapping.account.version,
            "role_version": mapping.version,
        }
        for role, mapping in mappings.items()
    }


def _lines_evidence(allocations: Sequence[CostAllocation]) -> list[dict[str, str]]:
    return [
        {
            "receipt_line_id": str(line.receipt_line_id),
            "layer_id": str(line.layer_id),
            "basis_amount": money(line.basis_amount),
            "allocated_irr": money(line.allocated_irr),
            "remaining_share_irr": money(line.remaining_share_irr),
            "remaining_quantity": money(line.remaining_quantity),
            "consumed_share_irr": money(line.consumed_share_irr),
        }
        for line in allocations
    ]


def _draft(
    cost: PurchaseCostDocument,
    mappings: dict[str, _Mapping],
    allocations: Sequence[CostAllocation],
) -> DraftInput:
    consumed = sum((line.consumed_share_irr for line in allocations), Decimal(0))
    remaining = sum((line.remaining_share_irr for line in allocations), Decimal(0))
    lines = [
        LineInput(
            account_id=mappings["landed_cost_payable"].account.id,
            side="credit",
            amount=money(cost.amount_irr),
            unit="rial",
            description=cost.reference,
        )
    ]
    if remaining:
        lines.append(
            LineInput(
                account_id=mappings["inventory_landed_cost"].account.id,
                side="debit",
                amount=money(remaining),
                unit="rial",
                description=cost.reference,
            )
        )
    if consumed:
        lines.append(
            LineInput(
                account_id=mappings["cogs"].account.id,
                side="debit",
                amount=money(consumed),
                unit="rial",
                description=cost.reference,
            )
        )
    return DraftInput(cost.cost_date, cost.branch_id, f"هزینه خرید {cost.reference}", tuple(lines))


def _source_document(
    session: Session, access: CompanyAccess, document_id: uuid.UUID
) -> TradeDocument:
    access.require("purchasing", "view")
    document = session.scalar(
        select(TradeDocument).where(
            TradeDocument.company_id == access.company_id,
            TradeDocument.id == document_id,
        )
    )
    if document is None or document.warehouse_id is None:
        raise NotFoundError("purchase cost source document not found")
    _, scoped = documents.get_document(
        session,
        access,
        kind="purchase",
        order_id=document.order_id,
        document_type=cast(documents.DocumentType, document.document_type),
        document_id=document.id,
    )
    return scoped


def create(session: Session, access: CompanyAccess, *, values: CostInput) -> CostRecord:
    access = lock_current_membership(session, access)
    access.require("purchase_costs", "create")
    require_branch(session, access, values.branch_id, lock=True)
    if values.source_document_id:
        document = _source_document(session, access, values.source_document_id)
        if document.branch_id != values.branch_id:
            raise InvalidInputError(
                "purchase cost branch must match the source document", field_name="branch_id"
            )
    if values.basis not in ("value", "quantity", "weight"):
        raise InvalidInputError("unsupported purchase cost basis", field_name="basis")
    amount = Decimal(values.amount_irr)
    if (
        not amount.is_finite()
        or not 0 < amount < Decimal("1e24")
        or amount != amount.to_integral_value()
    ):
        raise InvalidInputError(
            "purchase cost must be a positive whole-rial amount", field_name="amount_irr"
        )
    reference = required_text(values.reference, "reference", maximum=MAX_REFERENCE)
    request_key = required_text(values.request_key, "idempotency_key", maximum=120)
    source = {
        "cost_date": values.cost_date,
        "branch_id": values.branch_id,
        "counterparty_id": values.counterparty_id,
        "basis": values.basis,
        "amount_irr": amount,
        "reference": reference,
        **({"source_document_id": values.source_document_id} if values.source_document_id else {}),
    }
    row = session.scalar(
        insert(PurchaseCostDocument)
        .values(
            id=uuid.uuid4(),
            company_id=access.company_id,
            request_key=request_key,
            request_digest=digest(source),
            created_by=access.actor.user_id,
            **source,
        )
        .on_conflict_do_nothing(index_elements=["company_id", "request_key"])
        .returning(PurchaseCostDocument)
    )
    if row is not None:
        return record(session, access, row)
    saved = session.scalar(
        select(PurchaseCostDocument).where(
            PurchaseCostDocument.company_id == access.company_id,
            PurchaseCostDocument.request_key == request_key,
        )
    )
    if (
        saved is None
        or saved.created_by != access.actor.user_id
        or saved.source_document_id != values.source_document_id
        or any(getattr(saved, field) != value for field, value in source.items())
    ):
        raise ConflictError("purchase cost request is already in use", field_name="idempotency_key")
    return record(session, access, saved)


def _lock_cost(session: Session, cost: PurchaseCostDocument) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:source, 0))"),
        {"source": f"didban.inventory.purchase-cost:{cost.company_id}:{cost.id}"},
    )


def _cost_allocations(
    session: Session,
    access: CompanyAccess,
    cost: PurchaseCostDocument,
    targets: Sequence[CostTarget],
) -> tuple[CostAllocation, ...]:
    warehouses: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for layer in session.scalars(
        select(InventoryCostLayer).where(
            InventoryCostLayer.company_id == access.company_id,
            InventoryCostLayer.id.in_({target.layer_id for target in targets}),
        )
    ):
        if not branch_visible(access, layer.branch_id) or layer.branch_id != cost.branch_id:
            raise InvalidInputError(
                "select posted purchase receipt lines from the cost document branch",
                field_name="lines",
            )
        warehouses[layer.warehouse_id].add(layer.item_id)
    for warehouse_id, item_ids in sorted(warehouses.items()):
        lock_stock_items(session, access.company_id, warehouse_id, item_ids)
    return plan_allocations(
        session,
        company_id=access.company_id,
        basis=cast(Basis, cost.basis),
        amount_irr=cost.amount_irr,
        cost_date=cost.cost_date,
        targets=targets,
    )


def prepare(
    session: Session, access: CompanyAccess, *, cost_id: uuid.UUID, review: PreparationInput
) -> CostRecord:
    access = lock_current_membership(session, access)
    access.require("purchase_costs", "create")
    cost = _scoped(session, access, cost_id)
    _lock_cost(session, cost)
    require_branch(session, access, cost.branch_id, lock=True)
    evidence = required_text(review.evidence, "evidence", maximum=MAX_EVIDENCE)
    targets = []
    for receipt_line_id in dict.fromkeys(line.receipt_line_id for line in review.lines):
        layer = session.scalar(
            select(InventoryCostLayer)
            .join(
                InventoryMovement,
                (InventoryMovement.company_id == InventoryCostLayer.company_id)
                & (InventoryMovement.id == InventoryCostLayer.movement_id),
            )
            .where(
                InventoryCostLayer.company_id == access.company_id,
                InventoryMovement.source_line_id == receipt_line_id,
                InventoryMovement.movement_kind == "purchase_receipt",
            )
        )
        if layer is None:
            raise InvalidInputError("select a posted purchase receipt line", field_name="lines")
        targets.append(CostTarget(layer.id, receipt_line_id))
    allocations = _cost_allocations(session, access, cost, targets)
    mappings = _mappings(session, access.company_id)
    journals.prepare_purchase_cost(
        session,
        access,
        cost_id=cost.id,
        expected_version=review.version,
        draft=_draft(cost, mappings, allocations),
        operation={
            "policy": _POLICY,
            "source": _source(cost),
            "evidence": evidence,
            "basis": cost.basis,
            "amount_irr": money(cost.amount_irr),
            "account_mappings": _mapping_evidence(mappings),
            "lines": _lines_evidence(allocations),
        },
    )
    return record(session, access, cost)


def post(
    session: Session,
    access: CompanyAccess,
    *,
    cost_id: uuid.UUID,
    version: int,
    approved_digest: str,
) -> CostRecord:
    access = lock_current_membership(session, access)
    access.require("purchase_costs", "approve")
    access.require("journals", "approve")
    access.require("journals", "post")
    cost = _scoped(session, access, cost_id)
    _lock_cost(session, cost)
    journal_record = journals.purchase_cost_detail(session, access, cost.id)
    if journal_record is None:
        raise NotFoundError("purchase cost journal draft not found")
    if journal_record.version != version or journal_record.digest != approved_digest:
        raise ConflictError("journal version changed", field_name="version")
    if journal_record.journal.posted_at is not None:
        return record(session, access, cost)
    require_branch(session, access, cost.branch_id, lock=True)
    operation = journal_record.revision.operation or {}
    targets = tuple(
        CostTarget(uuid.UUID(line["layer_id"]), uuid.UUID(line["receipt_line_id"]))
        for line in operation.get("lines", [])
    )
    allocations = _cost_allocations(session, access, cost, targets)
    if _lines_evidence(allocations) != operation.get("lines"):
        raise ConflictError("purchase cost allocation changed", field_name="version")
    posted = journals.post(
        session,
        access,
        journal_id=journal_record.id,
        version=version,
        approved_digest=approved_digest,
        purchase_cost_id=cost.id,
    )
    mappings = _mappings(session, access.company_id)
    if _mapping_evidence(mappings) != operation.get("account_mappings"):
        raise ConflictError("purchase cost account mapping changed", field_name="version")
    apply_allocations(
        session,
        company_id=access.company_id,
        document_id=cost.id,
        basis=cast(Basis, cost.basis),
        cost_date=cost.cost_date,
        amount_irr=cost.amount_irr,
        reference=cost.reference,
        posted_by=access.actor.user_id,
        posted_at=posted.journal.posted_at or datetime.now(UTC),
        journal_id=posted.id,
        source_kind="purchase_cost",
        source_document_id=cost.id,
        allocations=allocations,
    )
    return record(session, access, cost)


def list_costs(
    session: Session, access: CompanyAccess, limit: int, offset: int,
    source_document_id: uuid.UUID | None = None,
) -> list[CostRecord]:
    access.require("purchase_costs", "view")
    query = select(PurchaseCostDocument).where(PurchaseCostDocument.company_id == access.company_id)
    if source_document_id:
        source = _source_document(session, access, source_document_id)
        lines = select(TradeDocumentLine.id).where(
            TradeDocumentLine.company_id == access.company_id,
            TradeDocumentLine.document_id == source.id,
        )
        receipt_lines = lines if source.document_type == "movement" else select(
            TradeDocumentMatch.movement_line_id
        ).where(TradeDocumentMatch.company_id == access.company_id,
                TradeDocumentMatch.invoice_line_id.in_(lines))
        allocated = select(PurchaseCostLine.cost_id).where(
            PurchaseCostLine.company_id == access.company_id,
            PurchaseCostLine.receipt_line_id.in_(receipt_lines),
        )
        query = query.where(or_(PurchaseCostDocument.source_document_id == source.id,
                                PurchaseCostDocument.id.in_(allocated)))
    if access.branch_scope != "all":
        query = query.where(PurchaseCostDocument.branch_id.in_(access.branch_ids))
    query = query.order_by(PurchaseCostDocument.created_at.desc(), PurchaseCostDocument.id)
    rows = session.scalars(query.limit(limit).offset(offset))
    return [record(session, access, cost) for cost in rows]


def get(session: Session, access: CompanyAccess, cost_id: uuid.UUID) -> CostRecord:
    access.require("purchase_costs", "view")
    return record(session, access, _scoped(session, access, cost_id))


def record(session: Session, access: CompanyAccess, cost: PurchaseCostDocument) -> CostRecord:
    journal = journals.purchase_cost_detail(session, access, cost.id)
    if journal is None:
        return CostRecord(
            cost.id,
            cost.cost_date,
            cost.branch_id,
            cost.counterparty_id,
            cast(Basis, cost.basis),
            money(cost.amount_irr),
            cost.reference,
            "unprepared",
            None,
            None,
            None,
            None,
            None,
            [],
            None,
            cost.created_at,
            cost.source_document_id if access.can("purchasing", "view") else None,
        )
    operation = journal.revision.operation or {}
    lines = operation.get("lines", [])
    if access.branch_scope != "all" and lines:
        branches = session.scalars(
            select(InventoryCostLayer.branch_id).where(
                InventoryCostLayer.company_id == access.company_id,
                InventoryCostLayer.id.in_({uuid.UUID(line["layer_id"]) for line in lines}),
            )
        )
        if any(not branch_visible(access, branch_id) for branch_id in branches):
            raise NotFoundError("purchase cost document not found")
    return CostRecord(
        cost.id,
        cost.cost_date,
        cost.branch_id,
        cost.counterparty_id,
        cast(Basis, cost.basis),
        money(cost.amount_irr),
        cost.reference,
        "posted" if journal.journal.posted_at else "draft",
        journal.id,
        journal.journal.number,
        journal.version,
        journal.digest,
        operation.get("evidence"),
        lines,
        journal.journal.posted_at,
        cost.created_at,
        cost.source_document_id if access.can("purchasing", "view") else None,
    )
