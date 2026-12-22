"""Credit limits, confirmed order commitments and transfer to posted exposure."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy import ColumnElement, and_, func, or_, select, text
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.company import service as company_settings
from didban.errors import ConflictError, InvalidInputError, PermissionDeniedError
from didban.ledger.journal_inputs import digest, money, required_text
from didban.persistence.master_data_models import CounterpartyCommercialProfile, MasterDataRecord
from didban.persistence.sales_dispatch_models import SalesDispatchPosted
from didban.persistence.sales_invoice_models import (
    SalesInvoiceAllocation,
    SalesInvoiceDeliveryAllocation,
    SalesInvoiceReceivable,
)
from didban.persistence.stage2_models import CommercialCreditLimit
from didban.persistence.trade_document_models import TradeDocument, TradeDocumentLine
from didban.persistence.trade_models import SalesOrderConfirmation, TradeOrder, TradeOrderLine
from didban.settlement.invoice_balances import customer_posted_exposure
from didban.trade import orders


def lock_customer(session: Session, company_id: uuid.UUID, party_id: uuid.UUID) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.sales.credit:{company_id}:{party_id}"},
    )


def lock_credit_group(session: Session, company_id: uuid.UUID, group: str) -> None:
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"didban.sales.credit-group:{company_id}:{group}"},
    )


def _credit_profile(
    session: Session, company_id: uuid.UUID, party_id: uuid.UUID,
) -> CounterpartyCommercialProfile | None:
    # Commercial-profile amendments take an exclusive lock on the same party row.
    session.scalar(select(MasterDataRecord.id).where(
        MasterDataRecord.company_id == company_id, MasterDataRecord.id == party_id,
    ).with_for_update(read=True))
    return session.scalar(select(CounterpartyCommercialProfile).where(
        CounterpartyCommercialProfile.company_id == company_id,
        CounterpartyCommercialProfile.counterparty_id == party_id,
    ).order_by(CounterpartyCommercialProfile.version.desc()).limit(1))


def _dated_limit(
    session: Session, company_id: uuid.UUID, day: date, scope: ColumnElement[bool]
) -> CommercialCreditLimit | None:
    limit = CommercialCreditLimit
    records = list(session.scalars(select(limit).where(
        limit.company_id == company_id, scope, limit.valid_from <= day,
        or_(limit.valid_to.is_(None), limit.valid_to >= day),
    ).order_by(limit.valid_from.desc(), limit.id).limit(2)))
    if len(records) > 1 and records[0].valid_from == records[1].valid_from:
        raise ConflictError(
            "overlapping credit limits require review", field_name="counterparty_id"
        )
    return records[0] if records else None


def effective_limit(
    session: Session, company_id: uuid.UUID, party_id: uuid.UUID, day: date,
) -> CommercialCreditLimit | None:
    personal = _dated_limit(
        session, company_id, day, CommercialCreditLimit.counterparty_id == party_id
    )
    if personal is not None:
        return personal
    profile = _credit_profile(session, company_id, party_id)
    group = profile.details.get("credit_group") if profile is not None else None
    if not isinstance(group, str) or not group:
        return None
    lock_credit_group(session, company_id, group)
    return _dated_limit(session, company_id, day, CommercialCreditLimit.credit_group == group)


def _quantity_as_of(posting, document_id, day: date):
    line = TradeOrderLine
    return (
        select(func.coalesce(func.sum(TradeDocumentLine.quantity), 0))
        .join(
            posting,
            and_(
                posting.company_id == TradeDocumentLine.company_id,
                document_id == TradeDocumentLine.document_id,
            ),
        )
        .join(
            TradeDocument,
            and_(
                TradeDocument.company_id == TradeDocumentLine.company_id,
                TradeDocument.id == TradeDocumentLine.document_id,
            ),
        )
        .where(
            TradeDocumentLine.company_id == line.company_id,
            TradeDocumentLine.order_line_id == line.id,
            TradeDocument.document_date <= day,
        )
        .correlate(line)
        .scalar_subquery()
    )


def _matched_quantity(allocation, day: date):
    line = TradeOrderLine
    billed_line, dispatched_line = aliased(TradeDocumentLine), aliased(TradeDocumentLine)
    billed, dispatched = aliased(TradeDocument), aliased(TradeDocument)
    return (
        select(func.coalesce(func.sum(allocation.quantity), 0))
        .join_from(
            allocation,
            billed_line,
            and_(
                billed_line.company_id == allocation.company_id,
                billed_line.id == allocation.invoice_line_id,
            ),
        )
        .join(
            dispatched_line,
            and_(
                dispatched_line.company_id == allocation.company_id,
                dispatched_line.id == allocation.dispatch_line_id,
            ),
        )
        .join(
            billed,
            and_(
                billed.company_id == billed_line.company_id,
                billed.id == billed_line.document_id,
            ),
        )
        .join(
            dispatched,
            and_(
                dispatched.company_id == dispatched_line.company_id,
                dispatched.id == dispatched_line.document_id,
            ),
        )
        .where(
            allocation.company_id == line.company_id,
            billed_line.order_line_id == line.id,
            billed.document_date <= day,
            dispatched.document_date <= day,
        )
        .correlate(line)
        .scalar_subquery()
    )


def commitments(
    session: Session,
    access: CompanyAccess,
    party_id: uuid.UUID,
    day: date,
    *,
    candidate: uuid.UUID | None = None,
    company_wide: bool = False,
) -> Decimal:
    """Value the ordered units that have neither shipped nor become a receivable."""
    order, line, confirmed = TradeOrder, TradeOrderLine, SalesOrderConfirmation
    delivered = _quantity_as_of(SalesDispatchPosted, SalesDispatchPosted.dispatch_id, day)
    invoiced = _quantity_as_of(SalesInvoiceReceivable, SalesInvoiceReceivable.invoice_id, day)
    matched = _matched_quantity(SalesInvoiceAllocation, day) + _matched_quantity(
        SalesInvoiceDeliveryAllocation, day
    )
    remaining = func.greatest(line.quantity - delivered - invoiced + matched, 0)
    query = (
        select(func.coalesce(func.sum(remaining * line.unit_price_irr), 0))
        .join_from(
            order,
            line,
            and_(line.company_id == order.company_id, line.order_id == order.id),
        )
        .outerjoin(
            confirmed,
            and_(
                confirmed.company_id == order.company_id,
                confirmed.order_id == order.id,
            ),
        )
        .where(
            order.company_id == access.company_id,
            order.kind == "sale",
            order.counterparty_id == party_id,
            order.order_date <= day,
            confirmed.order_id.is_not(None) if candidate is None else order.id == candidate,
        )
    )
    if access.branch_scope != "all" and not company_wide:
        query = query.where(order.branch_id.in_(access.branch_ids))
    return session.scalar(query)


@dataclass(frozen=True)
class Exposure:
    receivables: Decimal
    delivered: Decimal
    committed: Decimal

    @property
    def total(self) -> Decimal:
        with localcontext(prec=60):
            return self.receivables + self.delivered + self.committed


def _exposure(
    session: Session,
    access: CompanyAccess,
    party_id: uuid.UUID,
    day: date,
) -> Exposure:
    opened, delivered = customer_posted_exposure(
        session,
        access,
        customer_id=party_id,
        as_of=day,
        for_company_credit_decision=True,
    )
    return Exposure(
        opened,
        delivered,
        commitments(
            session,
            access,
            party_id,
            day,
            company_wide=True,
        ),
    )


def approval_details(
    session: Session,
    access: CompanyAccess,
    order_id: uuid.UUID,
) -> tuple[TradeOrder, SalesOrderConfirmation | None]:
    order = orders.get_order(session, access, kind="sale", order_id=order_id)
    return order, session.get(SalesOrderConfirmation, (access.company_id, order_id))


def review_digest(order: TradeOrder) -> str:
    return digest((order.id, order.version, order.request_digest))


def approve(
    session: Session,
    access: CompanyAccess,
    *,
    order_id: uuid.UUID,
    version: int,
    approved_digest: str,
    exception_reason: str | None,
) -> tuple[TradeOrder, SalesOrderConfirmation]:
    access = orders.lock_current_membership(session, access)
    access.require("sales_orders", "approve")
    order = orders.get_order(session, access, kind="sale", order_id=order_id)
    if (version, approved_digest) != (order.version, review_digest(order)):
        raise ConflictError("order version changed", field_name="version")
    lock_customer(session, access.company_id, order.counterparty_id)
    recorded = session.get(SalesOrderConfirmation, (access.company_id, order_id))
    reason = required_text(exception_reason, "exception_reason") if exception_reason else None
    if recorded is not None:
        if recorded.exception_reason != reason:
            raise ConflictError(
                "order already has a credit decision",
                field_name="exception_reason",
            )
        return order, recorded
    master_data.require_reference(
        session,
        access,
        kind="counterparty",
        record_id=order.counterparty_id,
        field_name="counterparty_id",
        branch_id=order.branch_id,
    )
    limit = effective_limit(session, access.company_id, order.counterparty_id, order.order_date)
    current = _exposure(session, access, order.counterparty_id, order.order_date)
    amount = commitments(
        session,
        access,
        order.counterparty_id,
        order.order_date,
        candidate=order.id,
        company_wide=True,
    )
    with localcontext(prec=60):
        after = current.total + amount
    exceeds = limit is not None and after > limit.limit_irr
    if exceeds and reason is None:
        raise ConflictError("confirm a credit limit exception", field_name="exception_reason")
    if reason is not None and access.branch_scope != "all":
        raise PermissionDeniedError("a company-wide approver must review the credit exception")
    if reason is not None and not exceeds:
        raise InvalidInputError("credit exception is unnecessary", field_name="exception_reason")
    profile = (
        _credit_profile(session, access.company_id, order.counterparty_id)
        if limit and limit.credit_group else None
    )
    company_settings.issue_document_number(
        session, access, "sales_order", order.id, order.order_date
    )
    confirmation = SalesOrderConfirmation(
        company_id=access.company_id,
        order_id=order.id,
        order_version=version,
        order_digest=approved_digest,
        limit_id=limit.id if limit is not None else None,
        exception_reason=reason,
        approved_by=access.actor.user_id,
        basis={
            "as_of": order.order_date.isoformat(),
            "limit_version": limit.version if limit else None,
            "credit_group": limit.credit_group if limit else None,
            **({"commercial_profile_version": profile.version} if profile else {}),
            "limit_irr": money(limit.limit_irr) if limit else None,
            "order_irr": money(amount),
            "before_irr": money(current.total),
            "after_irr": money(after),
        },
    )
    session.add(confirmation)
    session.flush()
    record_audit(session, access, event="sales_order.confirmed", detail={"order_id": str(order.id)})
    return order, confirmation


@dataclass(frozen=True)
class PostingCredit:
    limit: Decimal
    prior: Decimal
    approved_exception_cap: Decimal | None


def posting_basis(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    day: date,
) -> PostingCredit | None:
    lock_customer(session, access.company_id, order.counterparty_id)
    limit = effective_limit(session, access.company_id, order.counterparty_id, day)
    if limit is None:
        return None
    confirmation = session.get(SalesOrderConfirmation, (access.company_id, order.id))
    if confirmation is None or (confirmation.order_version, confirmation.order_digest) != (
        order.version,
        review_digest(order),
    ):
        raise ConflictError("confirm the sales order before using customer credit")
    return PostingCredit(
        limit.limit_irr,
        _exposure(session, access, order.counterparty_id, day).total,
        Decimal(confirmation.basis["after_irr"])
        if confirmation.exception_reason and confirmation.limit_id == limit.id
        else None,
    )


def verify_posted(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    day: date,
    basis: PostingCredit | None,
) -> None:
    if basis is None:
        return
    after = _exposure(session, access, order.counterparty_id, day).total
    if after > max(basis.limit, basis.prior, basis.approved_exception_cap or Decimal(0)):
        raise ConflictError("posting would increase exposure beyond approved customer credit")
