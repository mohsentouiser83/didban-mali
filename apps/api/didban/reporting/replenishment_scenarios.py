"""Compare purchasing, transferring, and pausing against live replenishment evidence."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, localcontext
from typing import Annotated, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import InvalidInputError, NotFoundError
from didban.inventory import replenishment
from didban.ledger.journal_inputs import digest, money
from didban.persistence.models import Company

Price = Annotated[Decimal, Field(ge=0, max_digits=24, decimal_places=6)]


class Assumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    order_date: date
    purchase_unit_irr: Price | None = None
    transfer_charge_irr: Price | None = None
    transfer_arrival_date: date | None = None


@dataclass(frozen=True)
class Option:
    action: Literal["purchase", "transfer_then_purchase", "pause_purchase"]
    new_purchase_quantity: str
    candidate_transfer_quantity: str
    below_policy_minimum_quantity_at_target_date: str | None
    modeled_new_spend_irr: str | None
    change_in_new_spend_irr: str | None


@dataclass(frozen=True)
class Comparison:
    assumptions: Assumptions
    policy_id: uuid.UUID
    policy_version: int
    target_date: date
    baseline_evidence: dict[str, str | int | bool | None]
    transfers: tuple[replenishment.TransferSuggestion, ...]
    options: tuple[Option, ...]
    coverage_limits: tuple[str, ...]
    source_version: str
    planning_path: str
    transfer_path: str


def _plan(
    session: Session, access: CompanyAccess, inputs: Assumptions
) -> replenishment.PlanningRow:
    rows = replenishment.planning(
        session, access, warehouse_id=inputs.warehouse_id, order_date=inputs.order_date,
        limit=None, offset=0, item_id=inputs.item_id,
    )
    match = next((row for row in rows if row.policy.branch_id == inputs.branch_id), None)
    if match is None:
        raise NotFoundError("active replenishment policy not found")
    return match


def _spend(quantity: Decimal, unit_price: Decimal | None) -> Decimal | None:
    if quantity == 0:
        return Decimal(0)
    return quantity * unit_price if unit_price is not None else None


def _options(
    plan: replenishment.PlanningRow,
    inputs: Assumptions,
    transfers: tuple[replenishment.TransferSuggestion, ...],
) -> tuple[Option, ...]:
    with localcontext(prec=65):
        zero = Decimal(0)
        planned = plan.sellable_quantity - plan.uncovered_reservation_quantity
        planned += plan.scheduled_purchase_quantity
        need = plan.proposed_quantity or zero
        quantity = sum((transfer.quantity for transfer in transfers), zero)
        timely = (
            inputs.transfer_arrival_date is not None
            and inputs.transfer_arrival_date <= plan.planned_receipt_date
        )
        remaining = max(zero, need - quantity) if timely else need
        purchase_spend = _spend(need, inputs.purchase_unit_irr)
        transfer_spend = _spend(remaining, inputs.purchase_unit_irr)
        charge = inputs.transfer_charge_irr if quantity else zero
        if transfer_spend is not None and charge is not None:
            transfer_spend += charge
        else:
            transfer_spend = None
        conditions = (
            ("purchase", need, zero, planned + need, purchase_spend),
            ("transfer_then_purchase", remaining, quantity,
             planned + remaining + (quantity if timely else zero), transfer_spend),
            ("pause_purchase", zero, zero, planned, zero),
        )
        return tuple(
            Option(
                action, money(new_quantity), money(transferred),
                None if transferred and inputs.transfer_arrival_date is None
                else money(max(zero, plan.policy.minimum_quantity - position)),
                money(spend) if spend is not None else None,
                money(spend - purchase_spend)
                if spend is not None and purchase_spend is not None else None,
            )
            for action, new_quantity, transferred, position, spend in conditions
        )


def compare(session: Session, access: CompanyAccess, inputs: Assumptions) -> Comparison:
    access.require("replenishment_analysis", "view")
    access.require("inventory", "view")
    access.require("purchasing", "view")
    profile = session.scalar(select(Company.profile).where(Company.id == access.company_id))
    if profile != "commercial":
        raise NotFoundError("commercial replenishment scenarios not found")
    arrival = inputs.transfer_arrival_date
    if arrival is not None and arrival < inputs.order_date:
        raise InvalidInputError(
            "transfer arrival precedes the order date", field_name="transfer_arrival_date"
        )
    plan = _plan(session, access, inputs)
    transfers = tuple(
        row for row in replenishment.transfer_preview(
            session, access, item_id=inputs.item_id, order_date=inputs.order_date,
        )
        if row.destination_warehouse_id == inputs.warehouse_id
        and row.branch_id == inputs.branch_id
        and (row.expires_on is None or row.expires_on >= (
            arrival or plan.planned_receipt_date
        ))
    )
    evidence = plan.review_evidence
    version = digest((
        access.company_id, inputs.model_dump(mode="json"), evidence, list(map(asdict, transfers)),
    ))
    prefix = f"/api/companies/{access.company_id}/stage2/replenishment"
    coverage = (
        "live_stock_position",
        "supplier_prices_and_transfer_timing_are_assumptions",
        "unconfirmed_demand_excluded",
        "existing_transit_arrivals_undated",
        "cash_payment_dates_unestimated",
    )
    planning = urlencode({"order_date": inputs.order_date, "warehouse_id": inputs.warehouse_id})
    transfer = urlencode({"order_date": inputs.order_date, "item_id": inputs.item_id})
    return Comparison(
        inputs, plan.policy.id, plan.policy.version, plan.planned_receipt_date, evidence,
        transfers, _options(plan, inputs, transfers), coverage, version,
        f"{prefix}/preview?{planning}", f"{prefix}/transfer-preview?{transfer}",
    )
