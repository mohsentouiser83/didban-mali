"""Version and enforce annual purchase budgets by branch, project and cost center."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, localcontext
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import master_data
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger.journal_inputs import digest, required_text
from didban.ledger.journal_references import branch_visible, require_branch
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal, JournalVersion
from didban.persistence.models import FiscalPeriod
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
    project_id: uuid.UUID | None = None
    cost_center_id: uuid.UUID | None = None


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


@dataclass(frozen=True, slots=True)
class Assessment:
    budget_id: uuid.UUID
    project_id: uuid.UUID | None
    cost_center_id: uuid.UUID | None
    budget_version: int
    version_digest: str
    overrun_policy: str
    actual_irr: Decimal
    committed_irr: Decimal
    order_commitment_irr: Decimal
    available_after_irr: Decimal

    @property
    def exceeds_limit(self) -> bool:
        return self.available_after_irr < 0 and self.order_commitment_irr > 0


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
    period = order_period(session, order)
    if period is not None:
        _lock(session, order.company_id, Scope(period.fiscal_year, order.branch_id))
    return period


def order_period(session: Session, order: TradeOrder) -> FiscalPeriod | None:
    return session.scalar(
        select(FiscalPeriod).where(
            FiscalPeriod.company_id == order.company_id,
            FiscalPeriod.start_date <= order.order_date,
            FiscalPeriod.end_date >= order.order_date,
        )
    )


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
            PurchaseBudget.project_id == scope.project_id,
            PurchaseBudget.cost_center_id == scope.cost_center_id,
        )
    )


def _require_scope(
    session: Session, access: CompanyAccess, scope: Scope, *, allow_inactive: bool = False,
) -> None:
    require_branch(
        session, access, scope.branch_id, lock=not allow_inactive, allow_inactive=allow_inactive,
    )
    for kind, identifier in (("project", scope.project_id), ("cost_center", scope.cost_center_id)):
        if identifier is not None:
            master_data.require_reference(
                session, access, record_id=identifier, kind=kind, field_name=f"{kind}_id",
                branch_id=scope.branch_id, allow_inactive=allow_inactive,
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
    *,
    importing: bool = False,
) -> VersionRecord:
    access = lock_current_membership(session, access)
    action = "import" if importing else ("create" if value.previous_version == 0 else "edit")
    access.require("budgets", action)
    _require_scope(session, access, scope)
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
            project_id=scope.project_id,
            cost_center_id=scope.cost_center_id,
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
    dimensions = (scope.project_id, scope.cost_center_id)
    checksum = digest(
        (
            budget.id,
            scope.fiscal_year,
            scope.branch_id,
            number,
            value.limit_irr,
            value.overrun_policy,
            evidence,
        ) + (dimensions if any(dimensions) else ())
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


def require_version_access(
    session: Session, access: CompanyAccess, budget_id: uuid.UUID, version: int,
) -> None:
    access.require("budgets", "view")
    budget = session.get(PurchaseBudget, (access.company_id, budget_id))
    if budget is None or not branch_visible(access, budget.branch_id) or session.get(
        PurchaseBudgetVersion, (access.company_id, budget_id, version),
    ) is None:
        raise NotFoundError("purchase budget revision not found")
    _require_scope(
        session, access, Scope(
            budget.fiscal_year, budget.branch_id, budget.project_id, budget.cost_center_id,
        ), allow_inactive=True,
    )


def approve(
    session: Session,
    access: CompanyAccess,
    scope: Scope,
    version: int,
    approved_digest: str,
) -> VersionRecord:
    access = lock_current_membership(session, access)
    access.require("budgets", "approve")
    _require_scope(session, access, scope)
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
    _require_scope(session, access, scope, allow_inactive=True)
    budget = _budget(session, access.company_id, scope)
    if budget is None:
        raise NotFoundError("purchase budget not found")
    query = _versions(budget).order_by(PurchaseBudgetVersion.version.desc()).limit(limit)
    if before is not None:
        query = query.where(PurchaseBudgetVersion.version < before)
    return list(session.execute(query).tuples())


def register_versions(
    session: Session, access: CompanyAccess, fiscal_year: int,
) -> list[tuple[Scope, list[VersionRecord]]]:
    access.require("budgets", "view")
    query = select(PurchaseBudget).where(
        PurchaseBudget.company_id == access.company_id,
        PurchaseBudget.fiscal_year == fiscal_year,
    )
    if access.branch_scope != "all":
        query = query.where(PurchaseBudget.branch_id.in_(access.branch_ids))
    result = []
    for budget in session.scalars(query.order_by(PurchaseBudget.id)):
        scope = Scope(fiscal_year, budget.branch_id, budget.project_id, budget.cost_center_id)
        try:
            _require_scope(session, access, scope, allow_inactive=True)
        except (PermissionDeniedError, NotFoundError, InvalidInputError):
            continue
        records = list(session.execute(
            _versions(budget).order_by(PurchaseBudgetVersion.version.desc())
        ).tuples())
        result.append((scope, records))
    return result


def _usage(
    session: Session,
    period: FiscalPeriod,
    scope: Scope,
    cutoff: BudgetCutoff | None = None,
) -> Usage:
    order, line, receipt = TradeOrder, TradeOrderLine, PurchaseReceiptLayer
    approval, returned = PurchaseOrderApproval, PurchaseReturnPosting
    order_query = (
        select(order.id)
        .where(
            order.company_id == period.company_id,
            order.kind == "purchase",
            order.branch_id == scope.branch_id,
            order.order_date.between(period.start_date, period.end_date),
        )
    )
    if scope.project_id is not None:
        order_query = order_query.where(order.project_id == scope.project_id)
    if scope.cost_center_id is not None:
        order_query = order_query.where(order.cost_center_id == scope.cost_center_id)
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
    _require_scope(session, access, scope, allow_inactive=True)
    period = _period(session, access.company_id, scope.fiscal_year)
    if not period.start_date <= cutoff.document_date <= period.end_date:
        raise InvalidInputError("budget cutoff is outside its fiscal year", field_name="as_of")
    usage = _usage(session, period, scope, cutoff)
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
    _require_scope(session, access, scope, allow_inactive=True)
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
        original, _active(session, budget), scenario, _usage(session, period, scope)
    )


def assess_order(
    session: Session,
    order: TradeOrder,
    period: FiscalPeriod | None,
    commitment_irr: Decimal,
    *,
    include_dimensions: bool = True,
) -> tuple[Assessment, ...]:
    if period is None:
        return ()
    budget = PurchaseBudget
    query = select(budget).where(
        budget.company_id == order.company_id,
        budget.fiscal_year == period.fiscal_year,
        budget.branch_id == order.branch_id,
        or_(budget.project_id.is_(None), budget.project_id == order.project_id),
        or_(budget.cost_center_id.is_(None), budget.cost_center_id == order.cost_center_id),
    )
    if not include_dimensions:
        query = query.where(budget.project_id.is_(None), budget.cost_center_id.is_(None))
    assessments = []
    for row in session.scalars(query.order_by(
        budget.project_id.nulls_first(), budget.cost_center_id.nulls_first(), budget.id,
    )):
        active = _active(session, row)
        if active is None:
            continue
        version, _ = active
        scope = Scope(period.fiscal_year, order.branch_id, row.project_id, row.cost_center_id)
        usage = _usage(session, period, scope)
        assessments.append(Assessment(
            row.id, row.project_id, row.cost_center_id, version.version, version.digest,
            version.overrun_policy, usage.actual_irr, usage.committed_irr, commitment_irr,
            usage.available(version.limit_irr, commitment_irr),
        ))
    return tuple(assessments)


def exception_digest(versions: list[tuple[uuid.UUID, str]]) -> str | None:
    if len(versions) == 1:
        return versions[0][1]
    return digest(sorted(versions)) if versions else None


def decide_order(
    session: Session,
    access: CompanyAccess,
    order: TradeOrder,
    period: FiscalPeriod | None,
    *,
    commitment_irr: Decimal,
    exception_reason: str | None,
    exception_budget_digest: str | None,
) -> tuple[PurchaseBudgetOrderDecision, ...]:
    assessments = assess_order(session, order, period, commitment_irr)
    overruns = [review for review in assessments if review.exceeds_limit]
    if overruns:
        if exception_reason is None or any(review.overrun_policy == "block" for review in overruns):
            raise ConflictError(
                "purchase approval exceeds the approved budget", field_name="exception_reason"
            )
        access.require("budgets", "approve")
        if any(review.project_id or review.cost_center_id for review in overruns):
            access.require("dimensions", "view")
        expected = exception_digest([
            (review.budget_id, review.version_digest) for review in overruns
        ])
        if exception_budget_digest != expected:
            raise ConflictError(
                "approved purchase budget changed", field_name="exception_budget_digest"
            )
    elif exception_reason is not None:
        raise InvalidInputError(
            "this order does not require an exception" if assessments
            else "no approved purchase budget applies",
            field_name="exception_reason",
        )

    if overruns:
        provenance = access.permission_provenance.get(
            ("budgets", "approve"), {"source": "access_profile"},
        )
        for review in overruns:
            record_audit(
                session,
                access,
                event="purchase_budget.exception_approved",
                detail={
                    "order_id": str(order.id),
                    "budget_id": str(review.budget_id),
                    "budget_version": review.budget_version,
                    "budget_digest": review.version_digest,
                    "membership_id": str(access.membership_id),
                    "permission_source": provenance["source"],
                    "permission_provenance": provenance,
                },
            )

    return tuple(PurchaseBudgetOrderDecision(
        company_id=access.company_id,
        order_id=order.id,
        budget_id=review.budget_id,
        budget_version=review.budget_version,
        actual_irr=review.actual_irr,
        committed_irr=review.committed_irr,
        order_commitment_irr=commitment_irr,
        available_after_irr=review.available_after_irr,
        exception_reason=exception_reason if review.exceeds_limit else None,
    ) for review in assessments)
