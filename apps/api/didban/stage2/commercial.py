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
from didban.errors import ConflictError, InvalidInputError, PermissionDeniedError
from didban.ledger.journal_references import require_branch
from didban.persistence.stage2_models import (
    CommercialContract,
    CommercialCreditLimit,
    CommercialPriceRule,
    InventoryConsignment,
    InventoryLotSerial,
    ReplenishmentSuggestion,
    TradeReturn,
    TradeReturnLine,
)
from didban.settlement.invoice_balances import customer_posted_exposure
from didban.trade import documents, orders, sales_credit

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
    access.require("stock_lots", "create")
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
    access = orders.lock_current_membership(session, access)
    access.require("consignments", "create")
    if not quantity.is_finite() or not 0 < quantity < Decimal("1e18"):
        raise InvalidInputError("quantity must be positive", field_name="quantity")
    warehouse = documents.get_active_warehouse(session, access, warehouse_id)
    require_branch(session, access, warehouse.branch_id)
    references = (("item", "item_id", item_id), ("counterparty", "owner_id", owner_id))
    for kind, field, record_id in references:
        master_data.require_reference(
            session, access, kind=kind, record_id=record_id, branch_id=warehouse.branch_id,
            field_name=field,
        )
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


def list_contracts(
    session: Session, access: CompanyAccess, counterparty_id: uuid.UUID | None = None,
) -> list[CommercialContract]:
    access.require("commercial_contracts", "view")
    if counterparty_id is not None:
        master_data.require_reference(
            session, access, record_id=counterparty_id, kind="counterparty",
            field_name="counterparty_id", allow_inactive=True,
        )
        reference_ids = [counterparty_id]
    else:
        reference_ids = [
            row.id for row in master_data.list_records(session, access, kind="counterparty")
            if row.branch_id is None
        ]
    return list(session.scalars(select(CommercialContract).where(
        CommercialContract.company_id == access.company_id,
        CommercialContract.counterparty_id.in_(reference_ids),
    ).order_by(CommercialContract.valid_from.desc(), CommercialContract.id)))


def list_prices(
    session: Session, access: CompanyAccess, item_id: uuid.UUID | None = None,
) -> list[CommercialPriceRule]:
    access.require("price_rules", "view")
    if item_id is not None:
        master_data.require_reference(session, access, record_id=item_id, kind="item",
                                      field_name="item_id", allow_inactive=True)
        reference_ids = [item_id]
    else:
        reference_ids = [row.id for row in master_data.list_records(session, access, kind="item")
                         if row.branch_id is None]
    query = select(CommercialPriceRule).where(
        CommercialPriceRule.company_id == access.company_id,
        CommercialPriceRule.item_id.in_(reference_ids),
    )
    if access.branch_scope != "all":
        query = query.where(or_(CommercialPriceRule.branch_id.is_(None),
                                CommercialPriceRule.branch_id.in_(access.branch_ids)))
    if not access.can("dimensions", "view"):
        query = query.where(CommercialPriceRule.sales_channel_id.is_(None))
    return list(session.scalars(query.order_by(CommercialPriceRule.valid_from.desc(),
                                              CommercialPriceRule.id)))


def list_credit_limits(
    session: Session, access: CompanyAccess, counterparty_id: uuid.UUID | None = None,
) -> list[CommercialCreditLimit]:
    access.require("customer_credit", "view")
    if counterparty_id is not None:
        master_data.require_reference(
            session, access, record_id=counterparty_id, kind="counterparty",
            field_name="counterparty_id", allow_inactive=True,
        )
        reference_ids = [counterparty_id]
    else:
        reference_ids = [
            row.id for row in master_data.list_records(session, access, kind="counterparty")
            if row.branch_id is None
        ]
    return list(session.scalars(select(CommercialCreditLimit).where(
        CommercialCreditLimit.company_id == access.company_id,
        CommercialCreditLimit.counterparty_id.in_(reference_ids),
    ).order_by(CommercialCreditLimit.valid_from.desc(), CommercialCreditLimit.id)))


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
    access.require("commercial_contracts", "create")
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


def price_contract(
    session: Session, access: CompanyAccess, contract_id: uuid.UUID, day: date,
) -> CommercialContract:
    contract = session.scalar(select(CommercialContract).where(
        CommercialContract.company_id == access.company_id,
        CommercialContract.id == contract_id,
        CommercialContract.status == "active",
        CommercialContract.valid_from <= day,
        or_(CommercialContract.valid_to.is_(None), CommercialContract.valid_to >= day),
    ))
    if contract is None:
        raise InvalidInputError("select an active contract for the date", field_name="contract_id")
    master_data.require_reference(
        session, access, kind="counterparty", record_id=contract.counterparty_id,
        field_name="contract_id",
    )
    return contract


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
    branch_id: uuid.UUID | None = None,
    sales_channel_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
) -> CommercialPriceRule:
    access = orders.lock_current_membership(session, access)
    access.require("price_rules", "create")
    require_branch(session, access, branch_id, lock=True)
    if sales_channel_id is not None:
        master_data.require_reference(session, access, record_id=sales_channel_id,
                                      kind="sales_channel", field_name="sales_channel_id",
                                      branch_id=branch_id)
    master_data.require_reference(
        session, access, record_id=item_id, kind="item", field_name="item_id"
    )
    _valid_dates(valid_from, valid_to)
    if contract_id is not None:
        contract = price_contract(session, access, contract_id, valid_from)
        if contract.valid_to is not None and (valid_to is None or valid_to > contract.valid_to):
            raise InvalidInputError("price validity exceeds the contract", field_name="valid_to")
    if min_quantity <= 0 or unit_price_irr < 0 or (
        margin_floor_irr is not None and margin_floor_irr < 0
    ):
        raise InvalidInputError("invalid price rule")
    row = CommercialPriceRule(
        id=uuid.uuid4(),
        company_id=access.company_id,
        item_id=item_id,
        branch_id=branch_id,
        sales_channel_id=sales_channel_id,
        contract_id=contract_id,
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
    access.require("customer_credit", "approve")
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
    sales_credit.lock_customer(session, access.company_id, counterparty_id)
    if session.scalar(select(CommercialCreditLimit.id).where(
        CommercialCreditLimit.company_id == access.company_id,
        CommercialCreditLimit.counterparty_id == counterparty_id,
        CommercialCreditLimit.valid_from == valid_from,
    ).limit(1)) is not None:
        raise ConflictError("a credit limit already begins on this date", field_name="valid_from")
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


def list_credit_group_limits(
    session: Session, access: CompanyAccess
) -> list[CommercialCreditLimit]:
    access.require("customer_credit", "view")
    if access.branch_scope != "all":
        raise PermissionDeniedError("company-wide credit groups require all branches")
    return list(session.scalars(select(CommercialCreditLimit).where(
        CommercialCreditLimit.company_id == access.company_id,
        CommercialCreditLimit.credit_group.is_not(None),
    ).order_by(CommercialCreditLimit.credit_group, CommercialCreditLimit.valid_from.desc())))


def create_credit_group_limit(
    session: Session, access: CompanyAccess, *, credit_group: str, limit_irr: Decimal,
    valid_from: date, valid_to: date | None,
) -> CommercialCreditLimit:
    access = orders.lock_current_membership(session, access)
    access.require("customer_credit", "approve")
    if access.branch_scope != "all":
        raise PermissionDeniedError("company-wide credit groups require all branches")
    group = _text(credit_group, "credit_group", 40)
    _valid_dates(valid_from, valid_to)
    if limit_irr < 0:
        raise InvalidInputError("credit limit cannot be negative", field_name="limit_irr")
    sales_credit.lock_credit_group(session, access.company_id, group)
    if session.scalar(select(CommercialCreditLimit.id).where(
        CommercialCreditLimit.company_id == access.company_id,
        CommercialCreditLimit.credit_group == group,
        CommercialCreditLimit.valid_from == valid_from,
    ).limit(1)) is not None:
        raise ConflictError(
            "a group credit limit already begins on this date", field_name="valid_from"
        )
    row = CommercialCreditLimit(
        id=uuid.uuid4(), company_id=access.company_id, credit_group=group,
        limit_irr=limit_irr, valid_from=valid_from, valid_to=valid_to,
        version=1, created_by=access.actor.user_id,
    )
    session.add(row)
    record_audit(session, access, event="commercial_credit_group_limit.created",
                 detail={"id": str(row.id), "credit_group": group})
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
) -> tuple[CommercialCreditLimit | None, Decimal, Decimal, Decimal | None, Decimal, Decimal | None]:
    access.require("customer_credit", "view")
    master_data.require_reference(
        session,
        access,
        record_id=counterparty_id,
        kind="counterparty",
        field_name="counterparty_id",
        allow_inactive=True,
    )
    sales_credit.lock_customer(session, access.company_id, counterparty_id)
    chosen = sales_credit.effective_limit(session, access.company_id, counterparty_id, as_of)
    open_irr, unbilled_irr = customer_posted_exposure(
        session, access, customer_id=counterparty_id, as_of=as_of,
    )
    committed = sales_credit.commitments(session, access, counterparty_id, as_of)
    with localcontext(prec=50):
        headroom = (
            chosen.limit_irr - open_irr - unbilled_irr
            if chosen and access.branch_scope == "all" else None
        )
        available = headroom - committed if headroom is not None else None
    return chosen, open_irr, unbilled_irr, headroom, committed, available


def list_replenishment(
    session: Session, access: CompanyAccess, *, warehouse_id: uuid.UUID | None = None
) -> list[ReplenishmentSuggestion]:
    access.require("replenishment", "view")
    if access.branch_scope != "all":
        # Historical rows record no branch at creation, and warehouses can change branches.
        return []
    query = select(ReplenishmentSuggestion).where(
        ReplenishmentSuggestion.company_id == access.company_id
    )
    if warehouse_id:
        query = query.where(ReplenishmentSuggestion.warehouse_id == warehouse_id)
    return list(session.scalars(query.order_by(ReplenishmentSuggestion.created_at.desc())))
