"""Review replenishment requisitions, supplier quotes, and purchase drafts."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from typing import Literal

from sqlalchemy import Select, and_, or_, select, text
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.company import service as numbering
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.inventory import replenishment
from didban.inventory.ledger import current_profile
from didban.ledger.journal_inputs import digest, money, required_text
from didban.persistence.stage2_models import InventoryReplenishmentPolicy
from didban.persistence.trade_models import PurchaseRequisition, PurchaseSupplierQuote
from didban.trade import orders

Basis = Literal["current_stock", "after_transfers"]
Status = Literal["pending", "converted", "dismissed"]
QuoteDateStatus = Literal["valid", "not_yet_valid", "expired", "delivery_before_order"]


@dataclass(frozen=True, slots=True)
class RequisitionInput:
    policy_id: uuid.UUID
    order_date: date
    basis: Basis
    review_digest: str


@dataclass(frozen=True, slots=True)
class ConvertInput:
    version: int
    counterparty_id: uuid.UUID
    unit_price_irr: str


@dataclass(frozen=True, slots=True)
class ConvertQuoteInput:
    version: int
    quote_id: uuid.UUID
    comparison_digest: str
    reason: str


@dataclass(frozen=True, slots=True)
class DismissInput:
    version: int
    reason: str


@dataclass(frozen=True, slots=True)
class RequisitionRecord:
    requisition: PurchaseRequisition
    item_id: uuid.UUID
    warehouse_id: uuid.UUID
    branch_id: uuid.UUID | None
    number: str | None = None


@dataclass(frozen=True, slots=True)
class QuoteInput:
    supplier_id: uuid.UUID
    reference: str
    quoted_on: date
    valid_until: date
    expected_delivery_date: date | None
    quantity: str
    unit_price_irr: str
    evidence: str


@dataclass(frozen=True, slots=True)
class QuoteRecord:
    quote: PurchaseSupplierQuote
    total_irr: Decimal
    date_status: QuoteDateStatus
    number: str | None = None


@dataclass(frozen=True, slots=True)
class QuoteComparison:
    requisition: PurchaseRequisition
    comparison_digest: str
    quotes: tuple[QuoteRecord, ...]


def _require_view(access: CompanyAccess) -> None:
    access.require("inventory", "view")
    access.require("purchase_requisitions", "view")


def _scoped(
    access: CompanyAccess,
) -> Select[tuple[PurchaseRequisition, uuid.UUID, uuid.UUID, uuid.UUID | None]]:
    row, policy = PurchaseRequisition, InventoryReplenishmentPolicy
    query = (
        select(row, policy.item_id, policy.warehouse_id, policy.branch_id)
        .join(policy, and_(policy.company_id == row.company_id, policy.id == row.policy_id))
        .where(row.company_id == access.company_id)
    )
    if access.branch_scope != "all":
        query = query.where(policy.branch_id.in_(access.branch_ids))
    return query


def _get(
    session: Session,
    access: CompanyAccess,
    request_id: uuid.UUID,
    *,
    review: bool = False,
) -> RequisitionRecord:
    query = _scoped(access).where(PurchaseRequisition.id == request_id)
    if review:
        query = query.with_for_update(of=PurchaseRequisition).execution_options(
            populate_existing=True
        )
    result = session.execute(query).one_or_none()
    if result is None:
        raise NotFoundError("purchase requisition not found")
    return RequisitionRecord(*result, numbering.document_number(
        session, access.company_id, "purchase_requisition", request_id))


def get(session: Session, access: CompanyAccess, request_id: uuid.UUID) -> RequisitionRecord:
    _require_view(access)
    return _get(session, access, request_id)


def list_requests(
    session: Session,
    access: CompanyAccess,
    *,
    status: Status | None,
    warehouse_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[RequisitionRecord, ...]:
    _require_view(access)
    row = PurchaseRequisition
    query = _scoped(access).order_by(row.created_at.desc(), row.id)
    if status is not None:
        query = query.where(row.status == status)
    if warehouse_id is not None:
        query = query.where(InventoryReplenishmentPolicy.warehouse_id == warehouse_id)
    return tuple(
        RequisitionRecord(*result, numbering.document_number(
            session, access.company_id, "purchase_requisition", result[0].id))
        for result in session.execute(query.limit(limit).offset(offset))
    )


def _confirm_preview(
    session: Session,
    access: CompanyAccess,
    *,
    policy_id: uuid.UUID,
    order_date: date,
    review_digest: str,
    allow_legacy: bool = False,
) -> replenishment.PlanningRow:
    plan = replenishment.review_plan(session, access, policy_id=policy_id, order_date=order_date)
    if plan.review_digest != review_digest and not (
        allow_legacy and plan.legacy_review_digest == review_digest
    ):
        raise ConflictError("replenishment preview changed", field_name="review_digest")
    return plan


def _check_quantity(
    session: Session, company_id: uuid.UUID, item_id: uuid.UUID, quantity: Decimal
) -> None:
    orders.parse_decimal(money(quantity), "quantity", positive=True)
    scale = current_profile(session, company_id, item_id).quantity_scale
    if quantity.quantize(Decimal(1).scaleb(-scale)) != quantity:
        raise ConflictError(
            "suggested quantity exceeds current item precision", field_name="basis"
        )


def submit(
    session: Session,
    access: CompanyAccess,
    *,
    value: RequisitionInput,
    request_key: str,
) -> RequisitionRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("purchase_requisitions", "create")
    key = required_text(request_key, "idempotency_key", maximum=orders.MAX_REQUEST_KEY)
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:request, 0))"),
        {
            "request": f"didban.trade.requisitions:{access.company_id}:{key}",
        },
    )
    row = PurchaseRequisition
    saved = session.scalar(
        select(row).where(
            row.company_id == access.company_id,
            row.request_key == key,
        )
    )
    if saved is not None:
        if (
            saved.created_by != access.actor.user_id
            or saved.policy_id != value.policy_id
            or saved.order_date != value.order_date
            or saved.basis != value.basis
            or saved.preview_digest != value.review_digest
        ):
            raise ConflictError(
                "requisition request is already in use", field_name="idempotency_key"
            )
        return _get(session, access, saved.id)

    plan = _confirm_preview(
        session,
        access,
        policy_id=value.policy_id,
        order_date=value.order_date,
        review_digest=value.review_digest,
    )
    previews = {value.review_digest}
    if plan.legacy_review_digest is not None:
        previews.add(plan.legacy_review_digest)
    existing = session.scalar(
        select(row.id)
        .where(
            row.company_id == access.company_id,
            row.policy_id == value.policy_id,
            or_(
                row.status == "pending",
                and_(row.status == "converted", row.preview_digest.in_(previews)),
            ),
        )
        .limit(1)
    )
    if existing is not None:
        raise ConflictError("a requisition already covers this proposal", field_name="policy_id")
    quantity = (
        plan.proposed_quantity
        if value.basis == "current_stock"
        else plan.proposed_quantity_after_transfers
    )
    if quantity is None:
        raise InvalidInputError("the selected basis has no proposed quantity", field_name="basis")
    _check_quantity(session, access.company_id, plan.policy.item_id, quantity)
    request = PurchaseRequisition(
        id=uuid.uuid4(),
        company_id=access.company_id,
        policy_id=value.policy_id,
        policy_version=plan.policy.version,
        order_date=value.order_date,
        basis=value.basis,
        quantity=quantity,
        preview_digest=value.review_digest,
        evidence=plan.review_evidence,
        request_key=key,
        status="pending",
        version=1,
        created_by=access.actor.user_id,
    )
    session.add(request)
    numbering.issue_document_number(
        session, access, "purchase_requisition", request.id, request.order_date
    )
    record_audit(
        session,
        access,
        event="purchase_requisition.submitted",
        detail={
            "id": str(request.id),
            "policy_id": str(request.policy_id),
            "version": request.version,
        },
    )
    session.flush()
    return _get(session, access, request.id)


def _quote_record(
    session: Session, request: PurchaseRequisition, quote: PurchaseSupplierQuote,
) -> QuoteRecord:
    date_status: QuoteDateStatus = "valid"
    if quote.quoted_on > request.order_date:
        date_status = "not_yet_valid"
    elif quote.valid_until < request.order_date:
        date_status = "expired"
    elif (
        quote.expected_delivery_date is not None
        and quote.expected_delivery_date < request.order_date
    ):
        date_status = "delivery_before_order"
    with localcontext(prec=50):
        total = quote.quantity * quote.unit_price_irr
    return QuoteRecord(quote, total, date_status, numbering.document_number(
        session, quote.company_id, "supplier_quote", quote.id))


def _quote_query(request: PurchaseRequisition) -> Select[tuple[PurchaseSupplierQuote]]:
    quote = PurchaseSupplierQuote
    return select(quote).where(
        quote.company_id == request.company_id, quote.requisition_id == request.id
    )


def _comparison(session: Session, request: PurchaseRequisition) -> QuoteComparison:
    quote = PurchaseSupplierQuote
    rows = tuple(
        session.scalars(
            _quote_query(request).order_by(
                quote.unit_price_irr,
                quote.expected_delivery_date.nulls_last(),
                quote.id,
            )
        )
    )
    comparison_digest = digest(
        (
            request.id,
            request.order_date,
            money(request.quantity),
            request.preview_digest,
            tuple((row.id, row.request_digest) for row in rows),
        )
    )
    return QuoteComparison(
        request, comparison_digest, tuple(_quote_record(session, request, row) for row in rows)
    )


def compare_quotes(
    session: Session,
    access: CompanyAccess,
    request_id: uuid.UUID,
) -> QuoteComparison:
    access.require("counterparties", "view")
    return _comparison(session, get(session, access, request_id).requisition)


def submit_quote(
    session: Session,
    access: CompanyAccess,
    *,
    request_id: uuid.UUID,
    value: QuoteInput,
    request_key: str,
) -> QuoteRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("purchase_requisitions", "create")
    access.require("counterparties", "view")
    record = _get(session, access, request_id, review=True)
    request = record.requisition
    key = required_text(request_key, "idempotency_key", maximum=orders.MAX_REQUEST_KEY)
    reference = required_text(value.reference, "reference", maximum=120)
    evidence = required_text(value.evidence, "evidence", maximum=500)
    quantity = orders.parse_decimal(value.quantity, "quantity", positive=True)
    price = orders.parse_decimal(value.unit_price_irr, "unit_price_irr")
    request_digest = digest(
        (
            value.supplier_id,
            reference,
            value.quoted_on,
            value.valid_until,
            value.expected_delivery_date,
            money(quantity),
            money(price),
            evidence,
        )
    )
    quote = PurchaseSupplierQuote
    saved = session.scalar(_quote_query(request).where(quote.request_key == key))
    if saved is not None:
        if saved.request_digest != request_digest or saved.created_by != access.actor.user_id:
            raise ConflictError(
                "supplier quote request is already in use", field_name="idempotency_key"
            )
        return _quote_record(session, request, saved)
    if request.status != "pending":
        raise ConflictError("purchase requisition was already reviewed", field_name="version")
    if quantity != request.quantity:
        raise InvalidInputError("quote must cover the requested quantity", field_name="quantity")
    if value.valid_until < value.quoted_on:
        raise InvalidInputError("quote expiry precedes the offer date", field_name="valid_until")
    if value.expected_delivery_date is not None and value.expected_delivery_date < value.quoted_on:
        raise InvalidInputError(
            "expected delivery precedes the offer date", field_name="expected_delivery_date"
        )
    if (
        session.scalar(
            _quote_query(request).where(
                quote.supplier_id == value.supplier_id,
                quote.reference == reference,
            )
        )
        is not None
    ):
        raise ConflictError(
            "this supplier quote reference is already recorded", field_name="reference"
        )
    supplier = master_data.require_reference(
        session,
        access,
        record_id=value.supplier_id,
        kind="counterparty",
        field_name="supplier_id",
        branch_id=record.branch_id,
    )
    row = PurchaseSupplierQuote(
        id=uuid.uuid4(),
        company_id=request.company_id,
        requisition_id=request.id,
        supplier_id=supplier.id,
        supplier_name=supplier.name,
        reference=reference,
        quoted_on=value.quoted_on,
        valid_until=value.valid_until,
        expected_delivery_date=value.expected_delivery_date,
        quantity=quantity,
        unit_price_irr=price,
        evidence=evidence,
        request_key=key,
        request_digest=request_digest,
        created_by=access.actor.user_id,
    )
    session.add(row)
    numbering.issue_document_number(session, access, "supplier_quote", row.id, row.quoted_on)
    record_audit(
        session,
        access,
        event="purchase_supplier_quote.recorded",
        detail={
            "id": str(row.id),
            "requisition_id": str(request.id),
        },
    )
    session.flush()
    return _quote_record(session, request, row)


def _selected_quote(
    session: Session,
    request: PurchaseRequisition,
    decision: ConvertQuoteInput,
) -> PurchaseSupplierQuote:
    comparison = _comparison(session, request)
    if comparison.comparison_digest != decision.comparison_digest:
        raise ConflictError("supplier quote comparison changed", field_name="comparison_digest")
    selected = next((row for row in comparison.quotes if row.quote.id == decision.quote_id), None)
    if selected is None or selected.date_status != "valid":
        raise InvalidInputError(
            "select a valid quote for the planned order date", field_name="quote_id"
        )
    return selected.quote


def _convert(
    session: Session,
    access: CompanyAccess,
    record: RequisitionRecord,
    decision: ConvertInput | ConvertQuoteInput,
) -> None:
    request = record.requisition
    if isinstance(decision, ConvertQuoteInput):
        quote = _selected_quote(session, request, decision)
        supplier_id, price = quote.supplier_id, money(quote.unit_price_irr)
    else:
        if session.scalar(_quote_query(request).limit(1)) is not None:
            raise ConflictError("review the recorded supplier quotes", field_name="action")
        supplier_id, price = decision.counterparty_id, decision.unit_price_irr
    _confirm_preview(
        session,
        access,
        policy_id=request.policy_id,
        order_date=request.order_date,
        review_digest=request.preview_digest,
        allow_legacy=True,
    )
    _check_quantity(session, access.company_id, record.item_id, request.quantity)
    order = orders.create_draft(
        session,
        access,
        kind="purchase",
        request_key=f"requisition:{uuid.uuid4()}",
        draft=orders.OrderDraftInput(
            order_date=request.order_date,
            branch_id=record.branch_id,
            counterparty_id=supplier_id,
            lines=(orders.OrderLineInput(record.item_id, money(request.quantity), price),),
        ),
    )
    request.status = "converted"
    request.purchase_order_id = order.summary.id
    if isinstance(decision, ConvertQuoteInput):
        request.selected_quote_id = decision.quote_id
        request.quote_comparison_digest = decision.comparison_digest
        request.quote_selection_reason = decision.reason


def review(
    session: Session,
    access: CompanyAccess,
    *,
    request_id: uuid.UUID,
    decision: ConvertInput | ConvertQuoteInput | DismissInput,
) -> RequisitionRecord:
    access = orders.lock_current_membership(session, access)
    _require_view(access)
    access.require("purchase_requisitions", "approve")
    record = _get(session, access, request_id, review=True)
    request = record.requisition
    if not isinstance(decision, DismissInput):
        access.require("purchase_requisitions", "create")
        access.require("counterparties", "view")
        access.require("items", "view")
    if isinstance(decision, ConvertInput):
        price = money(orders.parse_decimal(decision.unit_price_irr, "unit_price_irr"))
        decision = replace(decision, unit_price_irr=price)
        outcome = digest(("convert", decision.version, decision.counterparty_id, price))
    elif isinstance(decision, ConvertQuoteInput):
        reason = required_text(decision.reason, "reason", maximum=500)
        decision = replace(decision, reason=reason)
        outcome = digest(
            (
                "convert_quote",
                decision.version,
                decision.quote_id,
                decision.comparison_digest,
                reason,
            )
        )
    else:
        reason = required_text(decision.reason, "reason", maximum=500)
        outcome = digest(("dismiss", decision.version, reason))
    if request.status != "pending":
        if request.reviewed_by == access.actor.user_id and request.resolution_digest == outcome:
            return record
        raise ConflictError("purchase requisition was already reviewed", field_name="version")
    if request.version != decision.version:
        raise ConflictError("purchase requisition version changed", field_name="version")

    if isinstance(decision, DismissInput):
        request.status = "dismissed"
        request.dismissal_reason = reason
    else:
        _convert(session, access, record, decision)
    request.version += 1
    request.reviewed_by = access.actor.user_id
    request.reviewed_at = datetime.now(UTC)
    request.resolution_digest = outcome
    record_audit(
        session,
        access,
        event="purchase_requisition.reviewed",
        detail={
            "id": str(request.id),
            "status": request.status,
            "version": request.version,
            "purchase_order_id": str(request.purchase_order_id)
            if request.purchase_order_id
            else None,
            "selected_quote_id": str(request.selected_quote_id)
            if request.selected_quote_id
            else None,
        },
    )
    session.flush()
    return record
