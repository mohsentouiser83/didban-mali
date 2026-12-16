"""Purchase and sales order drafts in the active company's trade workflow."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Final, Literal

from sqlalchemy import Select, func, select, text
from sqlalchemy.orm import Session

from didban.access.permissions import TRADE_ORDER_DRAFT_CREATED, TRADE_ORDER_MODULES
from didban.access.service import CompanyAccess, load_access, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger.journal_inputs import digest, money, required_text
from didban.persistence.models import Branch, Membership, User
from didban.persistence.trade_models import PurchaseOrderApproval, TradeOrder, TradeOrderLine
from didban.trade import pricing

OrderKind = Literal["purchase", "sale"]
OrderStatus = Literal["draft", "approved"]
DECIMAL_PATTERN: Final = r"^[0-9]{1,18}(\.[0-9]{1,6})?$"
MAX_LINES: Final = 100
MAX_REQUEST_KEY: Final = 120
_DECIMAL = re.compile(DECIMAL_PATTERN)


@dataclass(frozen=True)
class OrderLineInput:
    item_id: uuid.UUID
    quantity: str
    unit_price_irr: str
    price_rule_id: uuid.UUID | None = None


@dataclass(frozen=True)
class OrderDraftInput:
    order_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    lines: tuple[OrderLineInput, ...]


@dataclass(frozen=True)
class OrderSummary:
    id: uuid.UUID
    kind: str
    order_date: date
    branch_id: uuid.UUID | None
    counterparty_id: uuid.UUID
    counterparty_name: str
    version: int
    status: str
    subtotal_irr: str
    created_at: datetime


@dataclass(frozen=True)
class OrderLine:
    id: uuid.UUID
    position: int
    item_id: uuid.UUID
    item_name: str
    unit: str
    quantity: str
    unit_price_irr: str
    subtotal_irr: str
    price_rule_id: uuid.UUID | None = None


@dataclass(frozen=True)
class OrderRecord:
    summary: OrderSummary
    lines: tuple[OrderLine, ...]


def _scope_orders(access: CompanyAccess, kind: OrderKind) -> Select[tuple[TradeOrder]]:
    statement = select(TradeOrder).where(
        TradeOrder.company_id == access.company_id, TradeOrder.kind == kind
    )
    if access.branch_scope != "all":
        statement = statement.where(TradeOrder.branch_id.in_(access.branch_ids))
    return statement


def _summary(order: TradeOrder, subtotal: Decimal, *, approved: bool) -> OrderSummary:
    return OrderSummary(
        id=order.id,
        kind=order.kind,
        order_date=order.order_date,
        branch_id=order.branch_id,
        counterparty_id=order.counterparty_id,
        counterparty_name=order.counterparty_name,
        version=order.version,
        status="approved" if approved else "draft",
        subtotal_irr=money(subtotal),
        created_at=order.created_at,
    )


def list_orders(
    session: Session, access: CompanyAccess, *, kind: OrderKind, limit: int, offset: int
) -> list[OrderSummary]:
    access.require(TRADE_ORDER_MODULES[kind], "view")
    subtotal = (
        select(func.coalesce(func.sum(TradeOrderLine.quantity * TradeOrderLine.unit_price_irr), 0))
        .where(
            TradeOrderLine.company_id == TradeOrder.company_id,
            TradeOrderLine.order_id == TradeOrder.id,
        )
        .correlate(TradeOrder)
        .scalar_subquery()
    )
    approval = PurchaseOrderApproval
    approved = (
        select(approval.order_id)
        .where(
            approval.company_id == TradeOrder.company_id,
            approval.order_id == TradeOrder.id,
        )
        .exists()
    )
    query = (
        _scope_orders(access, kind)
        .add_columns(subtotal, approved)
        .order_by(TradeOrder.order_date.desc(), TradeOrder.created_at.desc(), TradeOrder.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return [
        _summary(order, amount, approved=is_approved)
        for order, amount, is_approved in session.execute(query)
    ]


def purchase_approval(session: Session, order: TradeOrder) -> PurchaseOrderApproval | None:
    if order.kind != "purchase":
        return None
    return session.get(PurchaseOrderApproval, (order.company_id, order.id))


def _record(session: Session, order: TradeOrder) -> OrderRecord:
    query = (
        select(TradeOrderLine)
        .where(TradeOrderLine.company_id == order.company_id, TradeOrderLine.order_id == order.id)
        .order_by(TradeOrderLine.position)
    )
    lines = []
    subtotal = Decimal(0)
    with localcontext() as context:
        # Two 24-digit inputs and up to 100 lines can exceed default precision.
        context.prec = 51
        for line in session.scalars(query):
            line_subtotal = line.quantity * line.unit_price_irr
            subtotal += line_subtotal
            lines.append(
                OrderLine(
                    id=line.id,
                    position=line.position,
                    item_id=line.item_id,
                    item_name=line.item_name,
                    unit=line.unit,
                    quantity=money(line.quantity),
                    unit_price_irr=money(line.unit_price_irr),
                    subtotal_irr=money(line_subtotal),
                    price_rule_id=line.price_rule_id,
                )
            )
    return OrderRecord(
        _summary(order, subtotal, approved=purchase_approval(session, order) is not None),
        tuple(lines),
    )


def get_order(
    session: Session, access: CompanyAccess, *, kind: OrderKind, order_id: uuid.UUID
) -> TradeOrder:
    access.require(TRADE_ORDER_MODULES[kind], "view")
    order = session.scalar(_scope_orders(access, kind).where(TradeOrder.id == order_id))
    if order is None:
        raise NotFoundError("order not found")
    return order


def order_detail(
    session: Session, access: CompanyAccess, *, kind: OrderKind, order_id: uuid.UUID
) -> OrderRecord:
    return _record(session, get_order(session, access, kind=kind, order_id=order_id))


def lock_current_membership(session: Session, access: CompanyAccess) -> CompanyAccess:
    # Membership and permission changes take an exclusive lock on the membership.
    # Hold the user and membership stable until the draft and its audit commit.
    user = session.get(
        User, access.actor.user_id, with_for_update={"read": True}, populate_existing=True
    )
    if user is None or not user.is_active or access.membership_id is None:
        raise PermissionDeniedError("order actions require active company membership")
    session.get(
        Membership, access.membership_id, with_for_update={"read": True}, populate_existing=True
    )
    return load_access(session, access.actor, access.company_id)


def _require_create_access(
    session: Session, access: CompanyAccess, kind: OrderKind
) -> CompanyAccess:
    current = lock_current_membership(session, access)
    current.require(TRADE_ORDER_MODULES[kind], "create")
    current.require("counterparties", "view")
    current.require("items", "view")
    return current


def _require_active_branch(session: Session, access: CompanyAccess, branch_id: uuid.UUID) -> None:
    branch = session.scalar(
        select(Branch.id)
        .where(Branch.id == branch_id, Branch.company_id == access.company_id, Branch.is_active)
        .with_for_update(read=True)
    )
    if branch is None:
        raise InvalidInputError("active branch not found", field_name="branch_id")


def parse_decimal(raw: str, field_name: str, *, positive: bool = False) -> Decimal:
    if not isinstance(raw, str) or not _DECIMAL.fullmatch(raw):
        raise InvalidInputError("invalid exact decimal", field_name=field_name)
    value = Decimal(raw)
    if positive and value <= 0:
        raise InvalidInputError("quantity must be positive", field_name=field_name)
    return value


def _parse_lines(
    draft: OrderDraftInput,
) -> tuple[tuple[uuid.UUID, Decimal, Decimal, uuid.UUID | None], ...]:
    if not 1 <= len(draft.lines) <= MAX_LINES:
        raise InvalidInputError(f"an order requires 1 to {MAX_LINES} lines", field_name="lines")
    return tuple(
        (
            line.item_id,
            parse_decimal(line.quantity, f"lines.{index}.quantity", positive=True),
            parse_decimal(line.unit_price_irr, f"lines.{index}.unit_price_irr"),
            line.price_rule_id,
        )
        for index, line in enumerate(draft.lines)
    )


def _prior_request(
    session: Session,
    access: CompanyAccess,
    *,
    kind: OrderKind,
    key: str,
    request_digest: str,
) -> TradeOrder | None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:request, 0))"),
        {"request": f"didban.trade.orders:{access.company_id}:{kind}:{key}"},
    )
    saved = session.scalar(
        select(TradeOrder).where(
            TradeOrder.company_id == access.company_id,
            TradeOrder.kind == kind,
            TradeOrder.request_key == key,
        )
    )
    if saved is not None and (
        saved.request_digest != request_digest or saved.created_by != access.actor.user_id
    ):
        raise ConflictError("order request is already in use", field_name="idempotency_key")
    return saved


def _save_lines(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    lines: tuple[tuple[uuid.UUID, Decimal, Decimal, uuid.UUID | None], ...],
) -> None:
    order_lines = []
    for index, (item_id, quantity, unit_price, price_rule_id) in enumerate(lines):
        item = master_data.require_reference(
            session,
            access,
            record_id=item_id,
            kind="item",
            field_name=f"lines.{index}.item_id",
            branch_id=order.branch_id,
        )
        if item.unit is None:
            raise InvalidInputError("item unit is missing", field_name=f"lines.{index}.item_id")
        if price_rule_id is not None:
            field_name = f"lines.{index}.price_rule_id"
            if order.kind != "sale":
                raise InvalidInputError(
                    "select a sales order for sales prices", field_name=field_name
                )
            pricing.require_rule(
                session,
                access.company_id,
                rule_id=price_rule_id,
                item_id=item_id,
                order_date=order.order_date,
                quantity=quantity,
                unit_price_irr=unit_price,
                field_name=field_name,
            )
        order_lines.append(
            TradeOrderLine(
                id=uuid.uuid4(),
                company_id=order.company_id,
                order_id=order.id,
                position=index + 1,
                item_id=item.id,
                item_name=item.name,
                unit=item.unit,
                quantity=quantity,
                unit_price_irr=unit_price,
                price_rule_id=price_rule_id,
            )
        )
    session.add_all(order_lines)
    session.flush()


def create_draft(
    session: Session,
    access: CompanyAccess,
    *,
    kind: OrderKind,
    request_key: str,
    draft: OrderDraftInput,
) -> OrderRecord:
    access = _require_create_access(session, access, kind)
    if access.branch_scope != "all" and draft.branch_id not in access.branch_ids:
        raise PermissionDeniedError("order is outside your branch scope", field_name="branch_id")
    key = required_text(request_key, "idempotency_key", maximum=MAX_REQUEST_KEY)
    lines = _parse_lines(draft)
    request_digest = digest(
        (
            draft.order_date,
            draft.branch_id,
            draft.counterparty_id,
            [
                (item_id, money(quantity), money(price))
                + ((price_rule_id,) if price_rule_id is not None else ())
                for item_id, quantity, price, price_rule_id in lines
            ],
        )
    )
    saved = _prior_request(session, access, kind=kind, key=key, request_digest=request_digest)
    if saved is not None:
        return _record(session, saved)
    if draft.branch_id is not None:
        _require_active_branch(session, access, draft.branch_id)
    counterparty = master_data.require_reference(
        session,
        access,
        record_id=draft.counterparty_id,
        kind="counterparty",
        field_name="counterparty_id",
        branch_id=draft.branch_id,
    )
    order = TradeOrder(
        id=uuid.uuid4(),
        company_id=access.company_id,
        kind=kind,
        order_date=draft.order_date,
        branch_id=draft.branch_id,
        counterparty_id=counterparty.id,
        counterparty_name=counterparty.name,
        request_key=key,
        request_digest=request_digest,
        version=1,
        status="draft",
        created_by=access.actor.user_id,
    )
    session.add(order)
    session.flush()
    _save_lines(session, access, order, lines)
    record_audit(
        session,
        access,
        event=TRADE_ORDER_DRAFT_CREATED,
        detail={
            "order_id": str(order.id),
            "kind": order.kind,
            "version": order.version,
            "branch_id": str(order.branch_id) if order.branch_id else None,
        },
    )
    return _record(session, order)
