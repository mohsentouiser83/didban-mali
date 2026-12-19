"""HTTP contracts for warehouse transfers and quarantine/release operations."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field

from didban.http.access_routes import company_scope
from didban.http.journal_routes import JournalOut, journal_out
from didban.http.security import CurrentActor
from didban.inventory import (
    branch_transfer_evidence,
    branch_transfers,
    linked_purchase_costs,
    operations,
    profiles,
    promotions,
)
from didban.ledger import journals

router = APIRouter(prefix="/api/companies/{company_id}/inventory", tags=["inventory operations"])


class LotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    lot_code: str = Field(min_length=1, max_length=60)
    expires_on: date | None = None


class LotOut(LotRequest):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


@router.get("/lots")
def list_lots(company_id: uuid.UUID, item_id: uuid.UUID, actor: CurrentActor) -> list[LotOut]:
    with company_scope(actor, company_id) as (session, access):
        return [LotOut.model_validate(lot) for lot in profiles.list_lots(session, access, item_id)]


@router.post("/lots", status_code=status.HTTP_201_CREATED)
def register_lot(company_id: uuid.UUID, body: LotRequest, actor: CurrentActor) -> LotOut:
    with company_scope(actor, company_id) as (session, access):
        return LotOut.model_validate(profiles.register_lot(session, access, **body.model_dump()))


class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID
    line_id: uuid.UUID
    document_date: date
    journal_id: uuid.UUID | None = None
    item_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=0)


class TransferReceiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID
    line_id: uuid.UUID
    document_date: date
    journal_id: uuid.UUID | None = None
    item_id: uuid.UUID
    transit_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=0)


class StateChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: uuid.UUID
    line_id: uuid.UUID
    document_date: date
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    quantity: Decimal = Field(gt=0)


class MovementOut(BaseModel):
    id: uuid.UUID
    posting_sequence: int
    quantity: Decimal
    value_irr: Decimal


class MovementPairOut(BaseModel):
    outbound: MovementOut
    inbound: MovementOut


def _outcome(value: operations.MovementPair) -> MovementPairOut:
    return MovementPairOut(
        outbound=MovementOut(
            id=value.outbound.movement_id,
            posting_sequence=value.outbound.posting_sequence,
            quantity=value.outbound.quantity,
            value_irr=value.outbound.value_irr,
        ),
        inbound=MovementOut(
            id=value.inbound.movement_id,
            posting_sequence=value.inbound.posting_sequence,
            quantity=value.inbound.quantity,
            value_irr=value.inbound.value_irr,
        ),
    )


@router.post("/transfers", response_model=MovementPairOut, status_code=status.HTTP_201_CREATED)
def create_transfer(
    company_id: uuid.UUID, body: TransferRequest, actor: CurrentActor
) -> MovementPairOut:
    with company_scope(actor, company_id) as (session, access):
        return _outcome(operations.create_transfer(session, access, **body.model_dump()))


@router.post("/transfers/receive", response_model=MovementPairOut)
def receive_transfer(
    company_id: uuid.UUID, body: TransferReceiveRequest, actor: CurrentActor
) -> MovementPairOut:
    with company_scope(actor, company_id) as (session, access):
        return _outcome(operations.receive_transfer(session, access, **body.model_dump()))


@router.post("/quarantine", response_model=MovementPairOut, status_code=status.HTTP_201_CREATED)
def quarantine(
    company_id: uuid.UUID, body: StateChangeRequest, actor: CurrentActor
) -> MovementPairOut:
    with company_scope(actor, company_id) as (session, access):
        return _outcome(
            operations.change_stock_state(
                session, access, from_state="available", to_state="quarantined", **body.model_dump()
            )
        )


@router.post("/release", response_model=MovementPairOut)
def release(
    company_id: uuid.UUID, body: StateChangeRequest, actor: CurrentActor
) -> MovementPairOut:
    with company_scope(actor, company_id) as (session, access):
        return _outcome(
            operations.change_stock_state(
                session, access, from_state="quarantined", to_state="available", **body.model_dump()
            )
        )


ROUTERS: tuple[APIRouter, ...] = (router,)


class BranchDispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_id: uuid.UUID
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    item_id: uuid.UUID
    lot_id: uuid.UUID | None = None
    document_date: date
    quantity: Decimal = Field(gt=0, lt=10**18, decimal_places=6)
    clearing_account_id: uuid.UUID
    reference: str = Field(min_length=1, max_length=120)


class BranchReceiptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_date: date
    quantity: Decimal | None = Field(default=None, gt=0, lt=10**18, decimal_places=6)


class BranchLossRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_date: date
    reason: str = Field(min_length=1, max_length=500)
    expense_account_id: uuid.UUID


class BranchTransferPostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class BranchTransferStageOut(BaseModel):
    transfer_id: uuid.UUID
    stage: branch_transfers.Stage
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    source_branch_id: uuid.UUID
    destination_branch_id: uuid.UUID
    item_id: uuid.UUID
    lot_id: uuid.UUID | None
    quantity: Decimal
    value_irr: Decimal
    reference: str
    clearing_account_id: uuid.UUID
    dispatch_journal_id: uuid.UUID | None = None
    dispatched_quantity: Decimal | None = None
    reason: str | None = None
    journal: JournalOut


def _branch_out(record: journals.JournalRecord) -> BranchTransferStageOut:
    evidence = record.revision.operation or {}
    if not branch_transfer_evidence.managed(evidence):
        raise ValueError("a branch transfer journal is required")
    return BranchTransferStageOut.model_validate({**evidence, "journal": journal_out(record)})


@router.get("/branch-transfers", response_model=list[BranchTransferStageOut])
def list_branch_transfers(
    company_id: uuid.UUID,
    actor: CurrentActor,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    transfer_id: uuid.UUID | None = None,
    posted_only: bool = False,
):
    with company_scope(actor, company_id) as (session, access):
        return [
            _branch_out(record)
            for record, _ in branch_transfers.list_transfers(
                session, access, limit, offset, transfer_id, posted_only
            )
        ]


@router.post("/branch-transfers/dispatch", response_model=BranchTransferStageOut)
def prepare_branch_dispatch(
    company_id: uuid.UUID, body: BranchDispatchRequest, actor: CurrentActor
):
    with company_scope(actor, company_id) as (session, access):
        return _branch_out(
            branch_transfers.prepare_dispatch(
                session, access, branch_transfers.TransferInput(**body.model_dump())
            )
        )


@router.post("/branch-transfers/{dispatch_id}/receipt", response_model=BranchTransferStageOut)
def prepare_branch_receipt(
    company_id: uuid.UUID, dispatch_id: uuid.UUID, body: BranchReceiptRequest, actor: CurrentActor
):
    with company_scope(actor, company_id) as (session, access):
        return _branch_out(
            branch_transfers.prepare_receipt(
                session, access, dispatch_id, body.document_date, body.quantity
            )
        )


@router.post("/branch-transfers/{journal_id}/post", response_model=BranchTransferStageOut)
def post_branch_transfer(
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: BranchTransferPostRequest,
    actor: CurrentActor,
):
    with company_scope(actor, company_id) as (session, access):
        return _branch_out(
            branch_transfers.post(session, access, journal_id, body.version, body.digest)
        )


@router.post("/branch-transfers/{dispatch_id}/loss", response_model=BranchTransferStageOut)
def prepare_branch_loss(
    company_id: uuid.UUID, dispatch_id: uuid.UUID, body: BranchLossRequest, actor: CurrentActor
) -> BranchTransferStageOut:
    with company_scope(actor, company_id) as (session, access):
        return _branch_out(
            branch_transfers.prepare_loss(
                session,
                access,
                dispatch_id,
                body.document_date,
                body.reason,
                body.expense_account_id,
            )
        )


class PromotionalIssueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_id: uuid.UUID
    warehouse_id: uuid.UUID
    item_id: uuid.UUID
    lot_id: uuid.UUID | None = None
    document_date: date
    quantity: Decimal = Field(gt=0, lt=10**18, decimal_places=6)
    expense_account_id: uuid.UUID
    reference: str = Field(min_length=1, max_length=240)


class PromotionalIssueOut(PromotionalIssueRequest):
    model_config = ConfigDict(extra="ignore")

    value_irr: Decimal
    journal: JournalOut


def _promo_out(record: journals.JournalRecord) -> PromotionalIssueOut:
    return PromotionalIssueOut.model_validate(
        {**record.revision.operation, "journal": journal_out(record)}
    )


@router.get("/promotional-issues", response_model=list[PromotionalIssueOut])
def list_promotional_issues(
    company_id: uuid.UUID,
    actor: CurrentActor,
    limit: int = Query(26, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[PromotionalIssueOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            _promo_out(record) for record in promotions.list_issues(session, access, limit, offset)
        ]


@router.post("/promotional-issues", response_model=PromotionalIssueOut)
def prepare_promotional_issue(
    company_id: uuid.UUID,
    body: PromotionalIssueRequest,
    actor: CurrentActor,
) -> PromotionalIssueOut:
    with company_scope(actor, company_id) as (session, access):
        return _promo_out(
            promotions.prepare(session, access, promotions.IssueInput(**body.model_dump()))
        )


@router.post("/promotional-issues/{journal_id}/post", response_model=PromotionalIssueOut)
def post_promotional_issue(
    company_id: uuid.UUID,
    journal_id: uuid.UUID,
    body: BranchTransferPostRequest,
    actor: CurrentActor,
) -> PromotionalIssueOut:
    with company_scope(actor, company_id) as (session, access):
        return _promo_out(promotions.post(session, access, journal_id, body.version, body.digest))


class LinkedPurchaseCostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    correction_id: uuid.UUID
    receipt_line_id: uuid.UUID
    document_date: date
    amount_irr: int
    clearing_account_id: uuid.UUID
    reference: str = Field(min_length=1, max_length=240)
    counterparty_id: uuid.UUID | None = None
    returned_freight: bool = False
    returned_expense_account_id: uuid.UUID | None = None
    returned_claim_account_id: uuid.UUID | None = None
    returned_claim_counterparty_id: uuid.UUID | None = None
    returned_claim_irr: int = Field(default=0, ge=0, lt=10**24)
    returned_evidence: str = Field(default="", max_length=500)


class LinkedPurchaseCostOut(LinkedPurchaseCostRequest):
    model_config = ConfigDict(extra="ignore")
    amount_irr: str
    returned_share_irr: str | None = None
    plan_digest: str
    member_count: int
    journal: JournalOut


class LinkedPurchaseCostApproval(BranchTransferPostRequest):
    journal_id: uuid.UUID


class LinkedPurchaseCostPostRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approvals: list[LinkedPurchaseCostApproval] = Field(min_length=1, max_length=100)


def _linked_cost_out(record: journals.JournalRecord) -> LinkedPurchaseCostOut:
    return LinkedPurchaseCostOut.model_validate(
        {
            **record.revision.operation,
            "member_count": len(record.revision.operation["members"]),
            "journal": journal_out(record),
        }
    )


@router.get("/linked-purchase-costs", response_model=list[LinkedPurchaseCostOut])
def list_linked_purchase_costs(
    company_id: uuid.UUID,
    actor: CurrentActor,
    limit: int = Query(26, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    with company_scope(actor, company_id) as (session, access):
        return [
            _linked_cost_out(row)
            for row in linked_purchase_costs.list_corrections(session, access, limit, offset)
        ]


@router.post("/linked-purchase-costs", response_model=list[LinkedPurchaseCostOut])
def prepare_linked_purchase_cost(
    company_id: uuid.UUID, body: LinkedPurchaseCostRequest, actor: CurrentActor
):
    with company_scope(actor, company_id) as (session, access):
        return [
            _linked_cost_out(row)
            for row in linked_purchase_costs.prepare(
                session, access, linked_purchase_costs.CorrectionInput(**body.model_dump())
            )
        ]


@router.post(
    "/linked-purchase-costs/{correction_id}/post", response_model=list[LinkedPurchaseCostOut]
)
def post_linked_purchase_cost(
    company_id: uuid.UUID,
    correction_id: uuid.UUID,
    body: LinkedPurchaseCostPostRequest,
    actor: CurrentActor,
):
    with company_scope(actor, company_id) as (session, access):
        return [
            _linked_cost_out(row)
            for row in linked_purchase_costs.post(
                session,
                access,
                correction_id,
                {item.journal_id: (item.version, item.digest) for item in body.approvals},
            )
        ]
