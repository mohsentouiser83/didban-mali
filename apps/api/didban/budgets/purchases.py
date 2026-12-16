"""Version and enforce annual purchase budgets for individual order branches."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, localcontext
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import digest, required_text
from didban.ledger.journal_references import require_branch
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import FiscalPeriod, PermissionOverride
from didban.persistence.purchase_budget_models import (
    PurchaseBudget,
    PurchaseBudgetApproval,
    PurchaseBudgetOrderDecision,
    PurchaseBudgetVersion,
)
from didban.persistence.purchase_invoice_models import PurchaseReturnPosting
from didban.persistence.trade_models import PurchaseOrderApproval, TradeOrder, TradeOrderLine
from didban.trade.orders import lock_current_membership

OverrunPolicy = Literal["block", "allow_exception"]
VersionRecord = tuple[PurchaseBudgetVersion, PurchaseBudgetApproval | None]


@dataclass(frozen=True, slots=True)
class Scope:
    fiscal_year: int
    branch_id: uuid.UUID | None


@dataclass(frozen=True, slots=True)
class RevisionInput:
    previous_version: int
    limit_irr: Decimal
    overrun_policy: OverrunPolicy
    evidence: str


@dataclass(frozen=True, slots=True)
class Usage:
    receipts_irr: Decimal
    returns_irr: Decimal
    committed_irr: Decimal

    @property
    def actual_irr(self) -> Decimal:
        with localcontext(prec=65):
            return self.receipts_irr - self.returns_irr

    def available(self, limit_irr: Decimal, additional: Decimal = Decimal(0)) -> Decimal:
        with localcontext(prec=65):
            return limit_irr - self.actual_irr - self.committed_irr - additional


@dataclass(frozen=True, slots=True)
class Variance:
    original: VersionRecord | None
    approved: VersionRecord | None
    scenario: VersionRecord | None
    usage: Usage


@dataclass(frozen=True)
class BudgetCutoff:
    document_date: date
    before: datetime

    @classmethod
    def through(cls, day: date) -> BudgetCutoff:
        if day == date.max:
            raise InvalidInputError("provide a supported budget cutoff", field_name="as_of")
        before = datetime.combine(day + timedelta(days=1), time.min, tzinfo=ZoneInfo("Asia/Tehran"))
        return cls(day, before)


def _lock(session: Session, company_id: uuid.UUID, scope: Scope, *, shared: bool = False) -> None:
    key = f"purchase-budget:{company_id}:{scope.fiscal_year}:{scope.branch_id}"
    lock = func.pg_advisory_xact_lock_shared if shared else func.pg_advisory_xact_lock
    session.execute(select(lock(func.hashtextextended(key, 0))))


def lock_order_scope(session: Session, order: TradeOrder) -> FiscalPeriod | None:
    """Serialize order approval and posted actuals with policy changes for the cohort."""
    period = session.scalar(
        select(FiscalPeriod).where(
            FiscalPeriod.company_id == order.company_id,
            FiscalPeriod.start_date <= order.order_date,
            FiscalPeriod.end_date >= order.order_date,
        )
    )
    if period is not None:
        _lock(session, order.company_id, Scope(period.fiscal_year, order.branch_id))
    return period


def _period(session: Session, company_id: uuid.UUID, year: int) -> FiscalPeriod:
    period = session.get(FiscalPeriod, (company_id, year))
    if period is None:
        raise NotFoundError("fiscal period not found", field_name="fiscal_year")
    return period


def _budget(session: Session, company_id: uuid.UUID, scope: Scope) -> PurchaseBudget | None:
    return session.scalar(
        select(PurchaseBudget).where(
            PurchaseBudget.company_id == company_id,
            PurchaseBudget.fiscal_year == scope.fiscal_year,
            PurchaseBudget.branch_id == scope.branch_id,
        )
    )


def _versions(budget: PurchaseBudget):
    version, approval = PurchaseBudgetVersion, PurchaseBudgetApproval
    return (
        select(version, approval)
        .outerjoin(
            approval,
            and_(
                approval.company_id == version.company_id,
                approval.budget_id == version.budget_id,
                approval.version == version.version,
            ),
        )
        .where(
            version.company_id == budget.company_id,
            version.budget_id == budget.id,
        )
    )


def _active(session: Session, budget: PurchaseBudget) -> VersionRecord | None:
    return (
        session.execute(
            _versions(budget)
            .where(PurchaseBudgetApproval.version.is_not(None))
            .order_by(PurchaseBudgetVersion.version.desc())
            .limit(1)
        )
        .tuples()
        .first()
    )


def revise(
    session: Session,
    access: CompanyAccess,
    scope: Scope,
    value: RevisionInput,
) -> VersionRecord:
    access = lock_current_membership(session, access)
    access.require("budgets", "create" if value.previous_version == 0 else "edit")
    require_branch(session, access, scope.branch_id, lock=True)
    _period(session, access.company_id, scope.fiscal_year)
    _lock(session, access.company_id, scope)
    budget = _budget(session, access.company_id, scope)
    if budget is None:
        if value.previous_version != 0:
            raise NotFoundError("purchase budget not found")
        budget = PurchaseBudget(
            company_id=access.company_id,
            id=uuid.uuid4(),
            fiscal_year=scope.fiscal_year,
            branch_id=scope.branch_id,
        )
        session.add(budget)
        session.flush()

    last = (
        session.execute(_versions(budget).order_by(PurchaseBudgetVersion.version.desc()).limit(1))
        .tuples()
        .first()
    )
    number = value.previous_version + 1
    evidence = required_text(value.evidence, "evidence")
    checksum = digest(
        (
            budget.id,
            scope.fiscal_year,
            scope.branch_id,
            number,
            value.limit_irr,
            value.overrun_policy,
            evidence,
        )
    )
    latest = last[0].version if last else 0
    if (
        number == latest
        and last[0].digest == checksum
        and last[0].created_by == access.actor.user_id
    ):
        return last
    if value.previous_version != latest:
        raise ConflictError("purchase budget version changed", field_name="previous_version")

    row = PurchaseBudgetVersion(
        company_id=budget.company_id,
        budget_id=budget.id,
        version=number,
        limit_irr=value.limit_irr,
        overrun_policy=value.overrun_policy,
        evidence=evidence,
        digest=checksum,
        created_by=access.actor.user_id,
    )
    session.add(row)
    record_audit(
        session,
        access,
        event="purchase_budget.version_created",
        detail={
            "budget_id": str(budget.id),
            "version": number,
            "digest": checksum,
        },
    )
    session.flush()
    return row, None


def approve(
    session: Session,
    access: CompanyAccess,
    scope: Scope,
    version: int,
    approved_digest: str,
) -> VersionRecord:
    access = lock_current_membership(session, access)
    access.require("budgets", "approve")
    require_branch(session, access, scope.branch_id, lock=True)
    _lock(session, access.company_id, scope)
    budget = _budget(session, access.company_id, scope)
    if budget is None:
        raise NotFoundError("purchase budget not found")
    record = (
        session.execute(_versions(budget).where(PurchaseBudgetVersion.version == version))
        .tuples()
        .first()
    )
    if record is None or record[0].digest != approved_digest:
        raise ConflictError("purchase budget version changed", field_name="version")
    row, saved = record
    if saved is not None:
        return row, saved
    # A scenario can become binding until a newer version has already taken effect.
    active = _active(session, budget)
    if active and active[0].version > version:
        raise ConflictError("a newer purchase budget version is approved", field_name="version")
    saved = PurchaseBudgetApproval(
        company_id=budget.company_id,
        budget_id=budget.id,
        version=version,
        approved_by=access.actor.user_id,
    )
    session.add(saved)
    record_audit(
        session,
        access,
        event="purchase_budget.approved",
        detail={
            "budget_id": str(budget.id),
            "version": version,
            "digest": approved_digest,
        },
    )
    session.flush()
    return row, saved


def versions(
    session: Session,
    access: CompanyAccess,
    scope: Scope,
    *,
    before: int | None,
    limit: int,
) -> list[VersionRecord]:
    access.require("budgets", "view")
    require_branch(session, access, scope.branch_id, allow_inactive=True)
    budget = _budget(session, access.company_id, scope)
    if budget is None:
        raise NotFoundError("purchase budget not found")
    query = _versions(budget).order_by(PurchaseBudgetVersion.version.desc()).limit(limit)
    if before is not None:
        query = query.where(PurchaseBudgetVersion.version < before)
    return list(session.execute(query).tuples())


def _usage(
    session: Session,
    period: FiscalPeriod,
    branch_id: uuid.UUID | None,
    cutoff: BudgetCutoff | None = None,
) -> Usage:
    order, line, receipt = TradeOrder, TradeOrderLine, PurchaseReceiptLayer
    approval, returned = PurchaseOrderApproval, PurchaseReturnPosting
    order_query = (
        select(order.id)
        .where(
            order.company_id == period.company_id,
            order.kind == "purchase",
            order.branch_id == branch_id,
            order.order_date.between(period.start_date, period.end_date),
        )
    )
    if cutoff is not None:
        order_query = order_query.where(order.order_date <= cutoff.document_date)
    scoped_orders = order_query.cte("budget_orders")
    receipt_query = (
        select(receipt.receipt_line_id, receipt.order_line_id, receipt.quantity, receipt.value_irr)
        .join(
            scoped_orders,
            scoped_orders.c.id == receipt.order_id,
        )
        .where(receipt.company_id == period.company_id)
    )
    if cutoff is not None:
        receipt_query = receipt_query.where(
            receipt.document_date <= cutoff.document_date, receipt.created_at < cutoff.before
        )
    receipts = receipt_query.cte("budget_receipts")
    received = (
        select(receipts.c.order_line_id, func.sum(receipts.c.quantity).label("quantity"))
        .group_by(receipts.c.order_line_id)
        .subquery()
    )
    actual = select(func.coalesce(func.sum(receipts.c.value_irr), 0)).scalar_subquery()
    returns = (
        select(func.coalesce(func.sum(returned.inventory_cost_irr), 0))
        .join(receipts, receipts.c.receipt_line_id == returned.receipt_line_id)
        .where(returned.company_id == period.company_id)
    )
    if cutoff is not None:
        returns = (
            returns.join(
                Journal,
                and_(
                    Journal.id == returned.journal_id,
                    Journal.company_id == returned.company_id,
                ),
            )
            .join(
                JournalVersion,
                and_(
                    JournalVersion.journal_id == Journal.id,
                    JournalVersion.company_id == Journal.company_id,
                    JournalVersion.version == Journal.current_version,
                ),
            )
            .where(
                JournalVersion.document_date <= cutoff.document_date,
                Journal.posted_at < cutoff.before,
            )
        )
    committed = (
        select(
            func.coalesce(
                func.sum(
                    (line.quantity - func.coalesce(received.c.quantity, 0)) * line.unit_price_irr,
                ),
                0,
            )
        )
        .join(scoped_orders, scoped_orders.c.id == line.order_id)
        .join(
            approval,
            and_(approval.company_id == line.company_id, approval.order_id == line.order_id),
        )
        .outerjoin(received, received.c.order_line_id == line.id)
        .where(line.company_id == period.company_id)
    )
    if cutoff is not None:
        committed = committed.where(approval.approved_at < cutoff.before)
    return Usage(
        *session.execute(
            select(actual, returns.scalar_subquery(), committed.scalar_subquery())
        ).one()
    )


def variance_at(
    session: Session,
    access: CompanyAccess,
    scope: Scope,
    cutoff: BudgetCutoff,
) -> Variance:
    access.require("budgets", "view")
    require_branch(session, access, scope.branch_id, allow_inactive=True)
    period = _period(session, access.company_id, scope.fiscal_year)
    if not period.start_date <= cutoff.document_date <= period.end_date:
        raise InvalidInputError("budget cutoff is outside its fiscal year", field_name="as_of")
    usage = _usage(session, period, scope.branch_id, cutoff)
    budget = _budget(session, access.company_id, scope)
    if budget is None:
        return Variance(None, None, None, usage)
    versions = _versions(budget).where(PurchaseBudgetApproval.approved_at < cutoff.before)
    original = session.execute(
        versions.order_by(PurchaseBudgetVersion.version).limit(1)
    ).tuples().first()
    active = session.execute(
        versions.order_by(PurchaseBudgetVersion.version.desc()).limit(1)
    ).tuples().first()
    return Variance(original, active, None, usage)


def variance(
    session: Session,
    access: CompanyAccess,
    scope: Scope,
    *,
    scenario_version: int | None,
) -> Variance:
    access.require("budgets", "view")
    require_branch(session, access, scope.branch_id, allow_inactive=True)
    period = _period(session, access.company_id, scope.fiscal_year)
    _lock(session, access.company_id, scope, shared=True)
    budget = _budget(session, access.company_id, scope)
    if budget is None:
        raise NotFoundError("purchase budget not found")
    original = (
        session.execute(
            _versions(budget)
            .where(PurchaseBudgetApproval.version.is_not(None))
            .order_by(PurchaseBudgetVersion.version)
            .limit(1)
        )
        .tuples()
        .first()
    )
    scenario = None
    if scenario_version is not None:
        scenario = (
            session.execute(
                _versions(budget).where(PurchaseBudgetVersion.version == scenario_version)
            )
            .tuples()
            .first()
        )
        if scenario is None:
            raise NotFoundError("purchase budget scenario not found", field_name="scenario_version")
    return Variance(
        original, _active(session, budget), scenario, _usage(session, period, scope.branch_id)
    )


def decide_order(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    period: FiscalPeriod | None,
    *,
    commitment_irr: Decimal,
    exception_reason: str | None,
    exception_budget_digest: str | None,
) -> PurchaseBudgetOrderDecision | None:
    budget = (
        None
        if period is None
        else _budget(session, access.company_id, Scope(period.fiscal_year, order.branch_id))
    )
    active = _active(session, budget) if budget else None
    if active is None:
        if exception_reason is not None:
            raise InvalidInputError(
                "no approved purchase budget applies", field_name="exception_reason"
            )
        return None

    version, _ = active
    usage = _usage(session, period, order.branch_id)
    available = usage.available(version.limit_irr, commitment_irr)
    if available < 0 and commitment_irr > 0:
        if version.overrun_policy != "allow_exception" or exception_reason is None:
            raise ConflictError(
                "purchase approval exceeds the approved budget", field_name="exception_reason"
            )
        access.require("budgets", "approve")
        if exception_budget_digest != version.digest:
            raise ConflictError(
                "approved purchase budget changed", field_name="exception_budget_digest"
            )
    elif exception_reason is not None:
        raise InvalidInputError(
            "this order does not require an exception", field_name="exception_reason"
        )

    if exception_reason is not None:
        override = session.get(PermissionOverride, (access.membership_id, "budgets", "approve"))
        record_audit(
            session,
            access,
            event="purchase_budget.exception_approved",
            detail={
                "order_id": str(order.id),
                "budget_id": str(budget.id),
                "budget_version": version.version,
                "budget_digest": version.digest,
                "membership_id": str(access.membership_id),
                "role": access.role,
                "permission_source": "member_override" if override is not None else "role_default",
            },
        )

    return PurchaseBudgetOrderDecision(
        company_id=access.company_id,
        order_id=order.id,
        budget_id=budget.id,
        budget_version=version.version,
        actual_irr=usage.actual_irr,
        committed_irr=usage.committed_irr,
        order_commitment_irr=commitment_irr,
        available_after_irr=available,
        exception_reason=exception_reason,
    )
