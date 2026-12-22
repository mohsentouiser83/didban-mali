"""Backend API for the remaining Stage 2 commercial workflows."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from didban.company import master_data
from didban.company import service as numbering
from didban.errors import NotFoundError
from didban.http.access_routes import company_scope
from didban.http.journal_routes import Digest, JournalOut, journal_out
from didban.http.security import CurrentActor
from didban.http.trade_order_routes import ISODate
from didban.inventory import allowances, consignments
from didban.inventory import replenishment as replenishment_service
from didban.ledger import journals
from didban.ledger.journal_references import require_branch
from didban.settlement import adjustments
from didban.stage2 import commercial
from didban.trade import pricing

router = APIRouter(prefix="/api/companies/{company_id}/stage2", tags=["stage 2 commercial"])


class ReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direction: Literal["purchase", "sale"]
    document_date: date
    warehouse_id: uuid.UUID
    counterparty_id: uuid.UUID
    reference: str = Field(min_length=1, max_length=120)
    request_key: str = Field(min_length=1, max_length=200)
    lines: list[dict[str, Any]] = Field(min_length=1, max_length=500)


class LotRequest(BaseModel):
    item_id: uuid.UUID
    lot_code: str = Field(min_length=1, max_length=60)
    expires_on: date | None = None
    serials: list[str] = Field(default_factory=list, max_length=10000)


class ConsignmentRequest(BaseModel):
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    owner_id: uuid.UUID
    quantity: Decimal = Field(gt=0)
    reference: str = Field(min_length=1, max_length=120)


class ConsignmentMovementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: consignments.Direction
    quantity: Decimal = Field(gt=0, lt=10**18, decimal_places=6)
    document_date: ISODate
    lot_id: uuid.UUID | None = None


class ConsignmentMovementOut(BaseModel):
    number: str | None = None
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_document_id: uuid.UUID
    direction: consignments.Direction
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    owner_id: uuid.UUID
    lot_id: uuid.UUID | None
    document_date: date
    quantity: Decimal
    value_irr: Decimal


class ValuationRequest(BaseModel):
    item_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    action_kind: Literal["write_down", "reversal"]
    as_of: date
    amount_irr: Decimal = Field(gt=0)
    net_realizable_value_irr: Decimal = Field(ge=0)
    evidence: dict[str, Any]


class ValuationPrepare(BaseModel):
    version: int = Field(strict=True, ge=1)


class ValuationApprove(ValuationPrepare):
    digest: Digest


class ValuationPostingOut(BaseModel):
    journal: JournalOut
    valuation_basis: dict[str, Any]


def _valuation_out(record: journals.JournalRecord) -> ValuationPostingOut:
    return ValuationPostingOut(
        journal=journal_out(record), valuation_basis=record.revision.operation,
    )


class ContractRequest(BaseModel):
    counterparty_id: uuid.UUID
    contract_kind: str = Field(min_length=1, max_length=40)
    valid_from: date
    valid_to: date | None = None
    terms: dict[str, Any]


class PriceRequest(BaseModel):
    item_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    sales_channel_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None
    price_group: str = Field(min_length=1, max_length=40)
    valid_from: date
    valid_to: date | None = None
    min_quantity: Decimal = Field(gt=0)
    unit_price_irr: Decimal = Field(ge=0)
    margin_floor_irr: Decimal | None = Field(default=None, ge=0)


class CreditRequest(BaseModel):
    counterparty_id: uuid.UUID
    limit_irr: Decimal = Field(ge=0)
    valid_from: date
    valid_to: date | None = None


class CreditGroupRequest(BaseModel):
    credit_group: str = Field(min_length=1, max_length=40)
    limit_irr: Decimal = Field(ge=0)
    valid_from: date
    valid_to: date | None = None


class CreditGroupOut(CreditGroupRequest):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version: int


class EffectivePriceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    item_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    sales_channel_id: uuid.UUID | None = None
    contract_id: uuid.UUID | None = None
    price_group: str
    valid_from: date
    valid_to: date | None
    min_quantity: Decimal
    unit_price_irr: Decimal
    margin_floor_irr: Decimal | None
    version: int


class CreditSnapshotOut(BaseModel):
    as_of: date
    coverage: Literal["company", "visible_branches"]
    limit_id: uuid.UUID | None
    limit_irr: Decimal | None
    credit_group: str | None = None
    open_receivables_irr: Decimal
    unbilled_deliveries_irr: Decimal
    posted_headroom_irr: Decimal | None
    order_commitments_irr: Decimal
    available_credit_irr: Decimal | None


class AdjustmentRequest(BaseModel):
    direction: Literal["refund", "offset", "write_off", "allowance", "release"]
    counterparty_id: uuid.UUID
    amount_irr: Decimal = Field(gt=0)
    reference: str = Field(min_length=1, max_length=120)
    source_invoice_id: uuid.UUID | None = None
    original_amount: Decimal | None = Field(default=None, gt=0)


class AdjustmentPrepare(BaseModel):
    version: int = Field(strict=True, ge=1)
    document_date: ISODate
    evidence: str = Field(min_length=1, max_length=500)
    source_return_id: uuid.UUID | None = None
    target_invoice_id: uuid.UUID | None = None
    instrument_id: uuid.UUID | None = None
    instrument_kind: Literal["cash_box", "bank_account"] | None = None
    refund_rate_date: ISODate | None = None
    refund_rate_version: int | None = Field(default=None, ge=1)
    refund_rate_irr: Decimal | None = Field(default=None, gt=0)
    refund_rate_source: str | None = None


class AdjustmentPostingOut(BaseModel):
    journal: JournalOut
    adjustment_basis: dict[str, Any]


def _adjustment_out(record: journals.JournalRecord) -> AdjustmentPostingOut:
    return AdjustmentPostingOut(
        journal=journal_out(record), adjustment_basis=record.revision.operation,
    )


PlanningQuantity = Annotated[
    Decimal, Field(ge=0, lt=replenishment_service.MAX_QUANTITY, decimal_places=6)
]
PlanningLimit = Annotated[int, Query(ge=1, le=200)]
PlanningOffset = Annotated[int, Query(ge=0)]


class ReplenishmentPolicyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    minimum_quantity: PlanningQuantity
    maximum_quantity: PlanningQuantity
    lead_time_days: int = Field(strict=True, ge=0, le=(date.max - date.min).days)
    enabled: bool = True
    version: Annotated[int, Field(strict=True, ge=1)] | None = None


class ReplenishmentPolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    minimum_quantity: Decimal
    maximum_quantity: Decimal
    lead_time_days: int
    enabled: bool
    version: int


class ReplenishmentPlanningRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    policy: ReplenishmentPolicyOut
    on_hand_quantity: Decimal
    quarantined_quantity: Decimal
    reserved_quantity: Decimal
    sellable_quantity: Decimal
    uncovered_reservation_quantity: Decimal
    in_transit_quantity: Decimal
    open_purchase_quantity: Decimal
    scheduled_purchase_quantity: Decimal = Field(
        description="Unreceived approved purchases due through the proposed receipt date."
    )
    overdue_purchase_quantity: Decimal
    proposed_quantity: Decimal | None = Field(
        description="Top-up after approved purchases due within the replenishment window."
    )
    proposed_quantity_after_transfers: Decimal | None = Field(
        description="Conditional top-up assuming all recorded in-transit stock is received."
    )
    planned_receipt_date: date
    review_digest: str


class ReplenishmentPlanningOut(BaseModel):
    order_date: date
    purchase_commitments_included: Literal[True] = True
    transfer_arrivals_dated: Literal[False] = False
    rows: list[ReplenishmentPlanningRow]


def _model(record: Any) -> dict[str, Any]:
    return {column.name: getattr(record, column.name) for column in record.__table__.columns}


@router.post("/returns")
def create_return(company_id: uuid.UUID, body: ReturnRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return _model(commercial.create_return(session, access, **body.model_dump()))


@router.post("/lots")
def create_lot(company_id: uuid.UUID, body: LotRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return _model(commercial.create_lot(session, access, **body.model_dump()))


class ConsignmentOut(ConsignmentRequest):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: str


class ValuationOut(ValuationRequest):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    journal_id: uuid.UUID | None
    status: str
    version: int


class AdjustmentOut(AdjustmentRequest):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    journal_id: uuid.UUID | None
    status: str
    version: int


@router.get("/consignments")
def list_consignments(
    company_id: uuid.UUID, actor: CurrentActor,
    limit: PlanningLimit = 50, offset: PlanningOffset = 0,
) -> list[ConsignmentOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = consignments.list_consignments(session, access, limit, offset)
        return [ConsignmentOut.model_validate(row) for row in rows]


@router.get("/valuation-actions")
def list_valuation_actions(
    company_id: uuid.UUID, actor: CurrentActor,
    limit: PlanningLimit = 50, offset: PlanningOffset = 0,
) -> list[ValuationOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = allowances.list_actions(session, access, limit, offset)
        return [ValuationOut.model_validate(row) for row in rows]


@router.get("/settlement-adjustments")
def list_adjustments(
    company_id: uuid.UUID, actor: CurrentActor,
    limit: PlanningLimit = 50, offset: PlanningOffset = 0,
    source_invoice_id: uuid.UUID | None = None,
) -> list[AdjustmentOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = adjustments.list_actions(session, access, limit, offset, source_invoice_id)
        return [AdjustmentOut.model_validate(row) for row in rows]


@router.post("/consignments")
def create_consignment(company_id: uuid.UUID, body: ConsignmentRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return _model(commercial.create_consign(session, access, **body.model_dump()))


@router.get("/consignments/{consignment_id}/movements")
def consignment_movements(
    company_id: uuid.UUID, consignment_id: uuid.UUID, actor: CurrentActor,
) -> list[ConsignmentMovementOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            ConsignmentMovementOut.model_validate(row).model_copy(update={"number":
                numbering.document_number(session, company_id,
                    "consignment_receipt" if row.direction == "in" else "consignment_dispatch",
                    row.id)})
            for row in consignments.history(session, access, consignment_id)
        ]


@router.post("/consignments/{consignment_id}/movements", status_code=201)
def post_consignment_movement(
    company_id: uuid.UUID, consignment_id: uuid.UUID, body: ConsignmentMovementRequest,
    actor: CurrentActor,
    request_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=120)],
) -> ConsignmentMovementOut:
    with company_scope(actor, company_id) as (session, access):
        row = consignments.post(
            session, access, consignment_id, request_key=request_key, **body.model_dump(),
        )
        return ConsignmentMovementOut.model_validate(row).model_copy(update={"number":
            numbering.document_number(session, company_id,
                "consignment_receipt" if row.direction == "in" else "consignment_dispatch",
                    row.id)})


@router.post("/valuation-actions")
def create_valuation_action(company_id: uuid.UUID, body: ValuationRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return _model(allowances.create(session, access, **body.model_dump()))


@router.get("/valuation-actions/{action_id}/posting")
def get_valuation_posting(
    company_id: uuid.UUID, action_id: uuid.UUID, actor: CurrentActor,
) -> ValuationPostingOut:
    with company_scope(actor, company_id) as (session, access):
        action = allowances.get(session, access, action_id)
        if action.journal_id is None:
            raise NotFoundError("valuation draft journal not found")
        return _valuation_out(journals.journal_detail(session, access, action.journal_id))


@router.put("/valuation-actions/{action_id}/posting")
def prepare_valuation_posting(
    company_id: uuid.UUID, action_id: uuid.UUID, body: ValuationPrepare, actor: CurrentActor,
) -> ValuationPostingOut:
    with company_scope(actor, company_id) as (session, access):
        return _valuation_out(allowances.prepare(session, access, action_id, version=body.version))


@router.post("/valuation-actions/{action_id}/posting/post")
def post_valuation(
    company_id: uuid.UUID, action_id: uuid.UUID, body: ValuationApprove, actor: CurrentActor,
) -> ValuationPostingOut:
    with company_scope(actor, company_id) as (session, access):
        access.require("inventory", "approve")
        action = allowances.get(session, access, action_id)
        if action.journal_id is None:
            raise NotFoundError("valuation draft journal not found")
        return _valuation_out(journals.post(
            session, access, journal_id=action.journal_id, version=body.version,
            approved_digest=body.digest,
        ))


class ContractOut(ContractRequest):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: str
    version: int


class CreditOut(CreditRequest):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    version: int


@router.get("/contracts")
def list_contracts(
    company_id: uuid.UUID, actor: CurrentActor, counterparty_id: uuid.UUID | None = None,
) -> list[ContractOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = commercial.list_contracts(session, access, counterparty_id)
        return [ContractOut.model_validate(row) for row in rows]


@router.get("/price-rules")
def list_prices(
    company_id: uuid.UUID, actor: CurrentActor, item_id: uuid.UUID | None = None,
) -> list[EffectivePriceOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = commercial.list_prices(session, access, item_id)
        return [EffectivePriceOut.model_validate(row) for row in rows]


@router.get("/credit-limits")
def list_credit_limits(
    company_id: uuid.UUID, actor: CurrentActor, counterparty_id: uuid.UUID | None = None,
) -> list[CreditOut]:
    with company_scope(actor, company_id) as (session, access):
        rows = commercial.list_credit_limits(session, access, counterparty_id)
        return [CreditOut.model_validate(row) for row in rows]


@router.get("/credit-group-limits", response_model=list[CreditGroupOut])
def list_credit_group_limits(company_id: uuid.UUID, actor: CurrentActor) -> list[CreditGroupOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            CreditGroupOut.model_validate(row)
            for row in commercial.list_credit_group_limits(session, access)
        ]


@router.post("/credit-group-limits", response_model=CreditGroupOut)
def create_credit_group_limit(company_id: uuid.UUID, body: CreditGroupRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return CreditGroupOut.model_validate(
            commercial.create_credit_group_limit(session, access, **body.model_dump())
        )


@router.post("/contracts")
def create_contract(company_id: uuid.UUID, body: ContractRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return _model(commercial.create_contract(session, access, **body.model_dump()))


@router.post("/price-rules")
def create_price_rule(company_id: uuid.UUID, body: PriceRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return _model(commercial.create_price_rule(session, access, **body.model_dump()))


@router.post("/credit-limits")
def create_credit_limit(company_id: uuid.UUID, body: CreditRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return _model(commercial.create_credit_limit(session, access, **body.model_dump()))


@router.get("/effective-price")
def effective_price(
    company_id: uuid.UUID,
    actor: CurrentActor,
    item_id: uuid.UUID,
    price_group: Annotated[str, Query(min_length=1, max_length=40)],
    order_date: date,
    quantity: Annotated[Decimal, Query(gt=0, lt=10**18, decimal_places=6)],
    branch_id: uuid.UUID | None = None,
    sales_channel_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
) -> EffectivePriceOut | None:
    with company_scope(actor, company_id) as (session, access):
        access.require("sales", "view")
        master_data.require_reference(
            session, access, record_id=item_id, kind="item", field_name="item_id",
        )
        require_branch(session, access, branch_id)
        if sales_channel_id is not None:
            master_data.require_reference(session, access, record_id=sales_channel_id,
                                          kind="sales_channel", field_name="sales_channel_id",
                                          branch_id=branch_id)
        if contract_id is not None:
            commercial.price_contract(session, access, contract_id, order_date)
        rule = pricing.effective_rule(
            session, access.company_id, item_id=item_id, group=price_group.strip(),
            order_date=order_date, quantity=quantity, branch_id=branch_id,
            sales_channel_id=sales_channel_id, contract_id=contract_id,
        )
        return EffectivePriceOut.model_validate(rule) if rule is not None else None


@router.get("/credit-snapshot")
def credit_snapshot(
    company_id: uuid.UUID, actor: CurrentActor, counterparty_id: uuid.UUID, as_of: date,
) -> CreditSnapshotOut:
    with company_scope(actor, company_id) as (session, access):
        rule, opened, unbilled, headroom, committed, available = commercial.credit_snapshot(
            session, access, counterparty_id=counterparty_id, as_of=as_of,
        )
        return CreditSnapshotOut(
            as_of=as_of,
            coverage="company" if access.branch_scope == "all" else "visible_branches",
            limit_id=rule.id if rule is not None else None,
            limit_irr=rule.limit_irr if rule is not None else None,
            credit_group=rule.credit_group if rule is not None else None,
            open_receivables_irr=opened,
            unbilled_deliveries_irr=unbilled,
            posted_headroom_irr=headroom,
            order_commitments_irr=committed,
            available_credit_irr=available,
        )


@router.post("/settlement-adjustments")
def create_adjustment(company_id: uuid.UUID, body: AdjustmentRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return _model(adjustments.create(session, access, **body.model_dump()))


@router.get("/settlement-adjustments/{action_id}/posting")
def get_settlement_adjustment(
    company_id: uuid.UUID, action_id: uuid.UUID, actor: CurrentActor,
) -> AdjustmentPostingOut:
    with company_scope(actor, company_id) as (session, access):
        action = adjustments.get(session, access, action_id)
        if action.journal_id is None:
            raise NotFoundError("adjustment draft journal not found")
        return _adjustment_out(journals.journal_detail(session, access, action.journal_id))


@router.put("/settlement-adjustments/{action_id}/posting")
def prepare_settlement_adjustment(
    company_id: uuid.UUID, action_id: uuid.UUID, body: AdjustmentPrepare, actor: CurrentActor,
) -> AdjustmentPostingOut:
    with company_scope(actor, company_id) as (session, access):
        return _adjustment_out(adjustments.prepare(
            session, access, action_id, body.version,
            adjustments.Review(**body.model_dump(exclude={"version"})),
        ))


@router.post("/settlement-adjustments/{action_id}/posting/post")
def post_settlement_adjustment(
    company_id: uuid.UUID, action_id: uuid.UUID, body: ValuationApprove, actor: CurrentActor,
) -> AdjustmentPostingOut:
    with company_scope(actor, company_id) as (session, access):
        access.require("settlements", "approve")
        action = adjustments.get(session, access, action_id)
        if action.journal_id is None:
            raise NotFoundError("adjustment draft journal not found")
        return _adjustment_out(journals.post(
            session, access, journal_id=action.journal_id, version=body.version,
            approved_digest=body.digest,
        ))


@router.get("/replenishment")
def replenishment(
    company_id: uuid.UUID, actor: CurrentActor, warehouse_id: uuid.UUID | None = None
):
    with company_scope(actor, company_id) as (session, access):
        return [
            _model(row)
            for row in commercial.list_replenishment(session, access, warehouse_id=warehouse_id)
        ]


@router.put("/replenishment/policies")
def save_replenishment_policy(
    company_id: uuid.UUID, body: ReplenishmentPolicyRequest, actor: CurrentActor,
) -> ReplenishmentPolicyOut:
    with company_scope(actor, company_id) as (session, access):
        policy = replenishment_service.save_policy(
            session, access, replenishment_service.PolicyInput(**body.model_dump())
        )
        return ReplenishmentPolicyOut.model_validate(policy)


@router.get("/replenishment/policies")
def list_replenishment_policies(
    company_id: uuid.UUID, actor: CurrentActor, warehouse_id: uuid.UUID | None = None,
    limit: PlanningLimit = 100, offset: PlanningOffset = 0,
    item_id: uuid.UUID | None = None,
) -> list[ReplenishmentPolicyOut]:
    with company_scope(actor, company_id) as (session, access):
        policies = replenishment_service.policies(
            session, access, warehouse_id=warehouse_id, limit=limit, offset=offset, item_id=item_id,
        )
        return [ReplenishmentPolicyOut.model_validate(policy) for policy in policies]


@router.get("/replenishment/transfer-preview")
def preview_replenishment_transfers(
    company_id: uuid.UUID, order_date: date, actor: CurrentActor, item_id: uuid.UUID | None = None,
) -> tuple[replenishment_service.TransferSuggestion, ...]:
    with company_scope(actor, company_id) as (session, access):
        return replenishment_service.transfer_preview(
            session, access, item_id=item_id, order_date=order_date,
        )


@router.get("/replenishment/preview")
def preview_replenishment(
    company_id: uuid.UUID, actor: CurrentActor, order_date: ISODate,
    warehouse_id: uuid.UUID | None = None, limit: PlanningLimit = 100, offset: PlanningOffset = 0,
) -> ReplenishmentPlanningOut:
    """Review the live stock position and model a new order on the supplied order date."""
    with company_scope(actor, company_id) as (session, access):
        rows = replenishment_service.planning(
            session, access, warehouse_id=warehouse_id, order_date=order_date,
            limit=limit, offset=offset,
        )
        return ReplenishmentPlanningOut(
            order_date=order_date,
            rows=[ReplenishmentPlanningRow.model_validate(row) for row in rows],
        )


ROUTERS: tuple[APIRouter, ...] = (router,)
