"""Stage 2 commercial extensions: returns, lots, consignment, valuation,
pricing, credit, replenishment and receivable adjustments.

The services in this module deliberately keep financial effects explicit. They create
reviewable records and inventory intents; posting of inventory effects remains in the
shared ledger transaction used by the existing trade workflows.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError
from didban.persistence.stage2_models import (
    CommercialContract,
    CommercialCreditLimit,
    CommercialPriceRule,
    InventoryConsignment,
    InventoryLotSerial,
    InventoryValuationAction,
    ReplenishmentSuggestion,
    SettlementAdjustment,
    TradeReturn,
    TradeReturnLine,
)
from didban.settlement.invoice_balances import customer_posted_exposure
from didban.trade import orders

MAX_REASON = 500


def _text(value: str, field: str, maximum: int = MAX_REASON) -> str:
    value = value.strip()
    if not value or len(value) > maximum or "\x00" in value:
        raise InvalidInputError(f"invalid {field}", field_name=field)
    return value


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def _require(access: CompanyAccess, action: str = "create") -> None:
    access.require(
        "inventory" if action == "inventory" else "sales", "view" if action == "view" else action
    )


def create_return(
    session: Session,
    access: CompanyAccess,
    *,
    direction: Literal["purchase", "sale"],
    document_date: date,
    warehouse_id: uuid.UUID,
    counterparty_id: uuid.UUID,
    reference: str,
    request_key: str,
    lines: list[dict[str, object]],
) -> TradeReturn:
    _require(access)
    key = _text(request_key, "request_key", 200)
    digest = _digest((direction, document_date, warehouse_id, counterparty_id, reference, lines))
    existing = session.scalar(
        select(TradeReturn).where(
            TradeReturn.company_id == access.company_id, TradeReturn.request_key == key
        )
    )
    if existing:
        if existing.request_digest != digest:
            raise ConflictError("return request is already in use", field_name="request_key")
        return existing
    record = TradeReturn(
        id=uuid.uuid4(),
        company_id=access.company_id,
        direction=direction,
        document_date=document_date,
        warehouse_id=warehouse_id,
        counterparty_id=counterparty_id,
        reference=_text(reference, "reference", 120),
        request_key=key,
        request_digest=digest,
        status="draft",
        version=1,
        created_by=access.actor.user_id,
    )
    session.add(record)
    session.flush()
    for position, line in enumerate(lines, 1):
        quantity = Decimal(str(line["quantity"]))
        if quantity <= 0:
            raise InvalidInputError(
                "quantity must be positive", field_name=f"lines.{position - 1}.quantity"
            )
        session.add(
            TradeReturnLine(
                company_id=access.company_id,
                return_id=record.id,
                position=position,
                item_id=uuid.UUID(str(line["item_id"])),
                quantity=quantity,
                unit_price_irr=Decimal(str(line.get("unit_price_irr", "0"))),
                source_line_id=uuid.UUID(str(line["source_line_id"]))
                if line.get("source_line_id")
                else None,
            )
        )
    session.flush()
    return record


def create_lot(
    session: Session,
    access: CompanyAccess,
    *,
    item_id: uuid.UUID,
    lot_code: str,
    expires_on: date | None,
    serials: list[str],
) -> InventoryLotSerial:
    access.require("inventory", "create")
    if not _text(lot_code, "lot_code", 60):
        raise InvalidInputError("lot code required", field_name="lot_code")
    if expires_on and expires_on < date.today():
        raise InvalidInputError("lot is expired", field_name="expires_on")
    row = InventoryLotSerial(
        id=uuid.uuid4(),
        company_id=access.company_id,
        item_id=item_id,
        lot_code=lot_code,
        expires_on=expires_on,
        serial_code=None,
        status="active",
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    for serial in serials:
        session.add(
            InventoryLotSerial(
                id=uuid.uuid4(),
                company_id=access.company_id,
                item_id=item_id,
                lot_code=lot_code,
                expires_on=expires_on,
                serial_code=_text(serial, "serial_code", 120),
                status="active",
                created_by=access.actor.user_id,
            )
        )
    session.flush()
    return row


def create_consign(
    session: Session,
    access: CompanyAccess,
    *,
    item_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    owner_id: uuid.UUID,
    quantity: Decimal,
    reference: str,
) -> InventoryConsignment:
    access.require("inventory", "create")
    if quantity <= 0:
        raise InvalidInputError("quantity must be positive", field_name="quantity")
    row = InventoryConsignment(
        id=uuid.uuid4(),
        company_id=access.company_id,
        item_id=item_id,
        warehouse_id=warehouse_id,
        owner_id=owner_id,
        quantity=quantity,
        status="active",
        reference=_text(reference, "reference", 120),
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    return row


def create_valuation_action(
    session: Session,
    access: CompanyAccess,
    *,
    item_id: uuid.UUID,
    warehouse_id: uuid.UUID | None,
    action_kind: Literal["write_down", "reversal"],
    as_of: date,
    amount_irr: Decimal,
    nr_value_irr: Decimal,
    evidence: dict,
) -> InventoryValuationAction:
    access.require("inventory", "create")
    if amount_irr <= 0 or nr_value_irr < 0 or not evidence:
        raise InvalidInputError("valuation action requires positive amount and evidence")
    row = InventoryValuationAction(
        id=uuid.uuid4(),
        company_id=access.company_id,
        item_id=item_id,
        warehouse_id=warehouse_id,
        action_kind=action_kind,
        as_of=as_of,
        amount_irr=amount_irr,
        net_realizable_value_irr=nr_value_irr,
        evidence=evidence,
        status="draft",
        version=1,
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    return row


def create_contract(
    session: Session,
    access: CompanyAccess,
    *,
    counterparty_id: uuid.UUID,
    contract_kind: str,
    valid_from: date,
    valid_to: date | None,
    terms: dict,
) -> CommercialContract:
    access = orders.lock_current_membership(session, access)
    access.require("sales", "create")
    master_data.require_reference(
        session,
        access,
        record_id=counterparty_id,
        kind="counterparty",
        field_name="counterparty_id",
    )
    _valid_dates(valid_from, valid_to)
    row = CommercialContract(
        id=uuid.uuid4(),
        company_id=access.company_id,
        counterparty_id=counterparty_id,
        contract_kind=_text(contract_kind, "contract_kind", 40),
        valid_from=valid_from,
        valid_to=valid_to,
        terms=terms,
        status="active",
        version=1,
        created_by=access.actor.user_id,
    )
    session.add(row)
    record_audit(session, access, event="commercial_contract.created", detail={"id": str(row.id)})
    session.flush()
    return row


def create_price_rule(
    session: Session,
    access: CompanyAccess,
    *,
    item_id: uuid.UUID,
    price_group: str,
    valid_from: date,
    valid_to: date | None,
    min_quantity: Decimal,
    unit_price_irr: Decimal,
    margin_floor_irr: Decimal | None,
) -> CommercialPriceRule:
    access = orders.lock_current_membership(session, access)
    access.require("sales", "create")
    master_data.require_reference(
        session, access, record_id=item_id, kind="item", field_name="item_id"
    )
    _valid_dates(valid_from, valid_to)
    if min_quantity <= 0 or unit_price_irr < 0:
        raise InvalidInputError("invalid price rule")
    row = CommercialPriceRule(
        id=uuid.uuid4(),
        company_id=access.company_id,
        item_id=item_id,
        price_group=_text(price_group, "price_group", 40),
        valid_from=valid_from,
        valid_to=valid_to,
        min_quantity=min_quantity,
        unit_price_irr=unit_price_irr,
        margin_floor_irr=margin_floor_irr,
        status="active",
        version=1,
        created_by=access.actor.user_id,
    )
    session.add(row)
    record_audit(session, access, event="commercial_price.created", detail={"id": str(row.id)})
    session.flush()
    return row


def create_credit_limit(
    session: Session,
    access: CompanyAccess,
    *,
    counterparty_id: uuid.UUID,
    limit_irr: Decimal,
    valid_from: date,
    valid_to: date | None,
) -> CommercialCreditLimit:
    access = orders.lock_current_membership(session, access)
    access.require("sales", "create")
    master_data.require_reference(
        session,
        access,
        record_id=counterparty_id,
        kind="counterparty",
        field_name="counterparty_id",
    )
    _valid_dates(valid_from, valid_to)
    if limit_irr < 0:
        raise InvalidInputError("credit limit cannot be negative", field_name="limit_irr")
    row = CommercialCreditLimit(
        id=uuid.uuid4(),
        company_id=access.company_id,
        counterparty_id=counterparty_id,
        limit_irr=limit_irr,
        valid_from=valid_from,
        valid_to=valid_to,
        version=1,
        created_by=access.actor.user_id,
    )
    session.add(row)
    record_audit(
        session, access, event="commercial_credit_limit.created", detail={"id": str(row.id)}
    )
    session.flush()
    return row


def _valid_dates(start: date, end: date | None) -> None:
    if end is not None and end < start:
        raise InvalidInputError("validity ends before it starts", field_name="valid_to")


def credit_snapshot(
    session: Session,
    access: CompanyAccess,
    *,
    counterparty_id: uuid.UUID,
    as_of: date,
) -> tuple[CommercialCreditLimit | None, Decimal, Decimal, Decimal | None]:
    access.require("sales", "view")
    master_data.require_reference(
        session,
        access,
        record_id=counterparty_id,
        kind="counterparty",
        field_name="counterparty_id",
        allow_inactive=True,
    )
    limit = CommercialCreditLimit
    records = session.scalars(
        select(limit)
        .where(
            limit.company_id == access.company_id,
            limit.counterparty_id == counterparty_id,
            limit.valid_from <= as_of,
            or_(limit.valid_to.is_(None), limit.valid_to >= as_of),
        )
        .order_by(limit.valid_from.desc(), limit.id)
        .limit(2)
    ).all()
    if len(records) > 1 and records[0].valid_from == records[1].valid_from:
        raise ConflictError(
            "overlapping credit limits require review", field_name="counterparty_id"
        )
    chosen = records[0] if records else None
    open_irr, unbilled_irr = customer_posted_exposure(
        session, access, customer_id=counterparty_id, as_of=as_of,
    )
    with localcontext(prec=50):
        headroom = (
            chosen.limit_irr - open_irr - unbilled_irr
            if chosen and access.branch_scope == "all" else None
        )
    return chosen, open_irr, unbilled_irr, headroom


def create_adjustment(
    session: Session,
    access: CompanyAccess,
    *,
    direction: str,
    counterparty_id: uuid.UUID,
    amount_irr: Decimal,
    reference: str,
    source_invoice_id: uuid.UUID | None = None,
) -> SettlementAdjustment:
    access.require("settlements", "create")
    if direction not in ("refund", "offset", "write_off") or amount_irr <= 0:
        raise InvalidInputError("invalid settlement adjustment")
    row = SettlementAdjustment(
        id=uuid.uuid4(),
        company_id=access.company_id,
        direction=direction,
        counterparty_id=counterparty_id,
        amount_irr=amount_irr,
        source_invoice_id=source_invoice_id,
        reference=_text(reference, "reference", 120),
        status="draft",
        version=1,
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    return row


def list_replenishment(
    session: Session, access: CompanyAccess, *, warehouse_id: uuid.UUID | None = None
) -> list[ReplenishmentSuggestion]:
    access.require("inventory", "view")
    if access.branch_scope != "all":
        # Historical rows record no branch at creation, and warehouses can change branches.
        return []
    query = select(ReplenishmentSuggestion).where(
        ReplenishmentSuggestion.company_id == access.company_id
    )
    if warehouse_id:
        query = query.where(ReplenishmentSuggestion.warehouse_id == warehouse_id)
    return list(session.scalars(query.order_by(ReplenishmentSuggestion.created_at.desc())))
