"""Financial readiness facts, authorized source routes and profile-specific review."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.budgets import purchases
from didban.errors import InvalidInputError, PermissionDeniedError
from didban.ledger import fiscal_close_cases
from didban.ledger.journal_inputs import money
from didban.ledger.ledger_reports import Basis, Filters
from didban.persistence.models import FiscalMonth, FiscalPeriod
from didban.reporting import commercial_review, standard
from didban.settlement import service as settlements
from didban.treasury import forecast, liquidity

CashModules = ("treasury", "reconciliation", "bank_accounts", "cashboxes")


@dataclass(frozen=True)
class Finding:
    kind: str
    source_id: uuid.UUID | None
    status: str
    verified_through: date | None
    relevant_amount_irr: str | None
    impact: str
    source_path: str | None


@dataclass(frozen=True)
class DecisionReadiness:
    as_of: date
    usable_cash_irr: str | None
    findings: list[Finding]
    coverage_limits: tuple[str, ...]
    policy_version: int = 1


@dataclass(frozen=True)
class FinancialReview:
    profile: str
    cadence: Literal["daily", "weekly", "monthly"]
    cash: forecast.CashForecast
    readiness: DecisionReadiness
    income: standard.Report | None
    unavailable_sources: tuple[str, ...]
    commercial: commercial_review.CommercialReview | None = None
    policy_version: int = 1
    monthly_controls: MonthlyControls | None = None


@dataclass(frozen=True)
class BudgetReview:
    fiscal_year: int
    branch_id: uuid.UUID | None
    order_branch_scope: Literal["selected_branch", "unassigned_branch"]
    as_of: date
    approved_limit_irr: str | None
    approved_version: int | None
    actual_irr: str
    committed_irr: str
    available_irr: str | None
    source_path: str


@dataclass(frozen=True)
class CloseBlocker:
    id: uuid.UUID
    control: str
    description: str
    version: int
    owner_membership_id: uuid.UUID
    source_path: str


@dataclass(frozen=True)
class MonthlyControls:
    purchase_budget: BudgetReview | None = None
    open_close_blockers: tuple[CloseBlocker, ...] | None = None


def _cash_findings(cash: liquidity.CashPosition, prefix: str) -> list[Finding]:
    return [
        Finding(
            "cash_account",
            row.instrument_id,
            row.status,
            row.verification.balance_date if row.verification else None,
            row.current_balance_irr,
            "usable_cash_unavailable" if row.current_balance_irr is None else "verified_cash_basis",
            f"{prefix}/reconciliation/open-items?"
            + urlencode({"bank_account_id": row.instrument_id, "through_value_date": cash.as_of})
            if row.status == "unreconciled_bank_activity" and row.kind == "bank_account"
            else f"{prefix}/liquidity/balances?as_of={cash.as_of}",
        )
        for row in cash.accounts
    ]


def _invoice_findings(
    session: Session,
    access: CompanyAccess,
    as_of: date,
    prefix: str,
) -> tuple[list[Finding], list[str]]:
    findings = []
    missing = []
    for direction, module in (("receipt", "sales"), ("payment", "purchasing")):
        if not all(
            access.can(source, "view") for source in (module, "settlements", "counterparties")
        ):
            missing.append(f"{direction}_invoice_scope")
            continue
        for invoice in settlements.open_items(session, access, direction=direction, as_of=as_of):
            if invoice.due_date is not None:
                continue
            findings.append(
                Finding(
                    "open_invoice",
                    invoice.invoice_id,
                    "missing_due_date",
                    None,
                    invoice.open_irr,
                    "expected_cash_date_unavailable",
                    f"{prefix}/settlements/{direction}/open-items?"
                    + urlencode({"as_of": as_of, "counterparty_id": invoice.counterparty_id}),
                )
            )
    return findings, missing


def read(
    session: Session,
    access: CompanyAccess,
    as_of: date,
    *,
    cash: liquidity.CashPosition | None = None,
) -> DecisionReadiness:
    access.require("data_readiness", "view")
    prefix = f"/api/companies/{access.company_id}"
    invoice_findings, limitations = _invoice_findings(session, access, as_of, prefix)
    if cash is None and all(access.can(module, "view") for module in CashModules):
        cash = liquidity.cash_position(session, access, as_of=as_of)
    if cash is None:
        return DecisionReadiness(
            as_of, None, invoice_findings, ("cash_account_scope", *limitations)
        )
    return DecisionReadiness(
        as_of,
        cash.usable_irr,
        [*_cash_findings(cash, prefix), *invoice_findings],
        (*cash.coverage_limits, *limitations),
    )


def month_to_date(session: Session, access: CompanyAccess, as_of: date) -> Filters | None:
    start = session.scalar(
        select(FiscalMonth.start_date).where(
            FiscalMonth.company_id == access.company_id,
            FiscalMonth.start_date <= as_of,
            FiscalMonth.end_date >= as_of,
        )
    )
    return Filters(None, start, as_of, None) if start is not None else None


def _budget_review(
    session: Session, access: CompanyAccess, scope: purchases.Scope, cutoff: purchases.BudgetCutoff
) -> BudgetReview | None:
    try:
        variance = purchases.variance_at(session, access, scope, cutoff)
    except PermissionDeniedError:
        return None
    approved = variance.approved[0] if variance.approved else None
    limit = approved.limit_irr if approved else None
    usage = variance.usage
    params = {"as_of": cutoff.document_date}
    if scope.branch_id is not None:
        params["branch_id"] = scope.branch_id
    prefix = f"/api/companies/{access.company_id}/budgets/purchases/{scope.fiscal_year}/variance"
    return BudgetReview(
        scope.fiscal_year, scope.branch_id,
        "selected_branch" if scope.branch_id is not None else "unassigned_branch",
        cutoff.document_date,
        money(limit) if limit is not None else None, approved.version if approved else None,
        money(usage.actual_irr), money(usage.committed_irr),
        money(usage.available(limit)) if limit is not None else None,
        f"{prefix}?{urlencode(params)}",
    )


def _open_blockers(
    session: Session, access: CompanyAccess, year: int, cutoff: purchases.BudgetCutoff
) -> tuple[CloseBlocker, ...] | None:
    try:
        rows = fiscal_close_cases.case_snapshot(session, access, year, before=cutoff.before)
    except PermissionDeniedError:
        return None
    prefix = f"/api/companies/{access.company_id}/periods/close-cases"
    return tuple(
        CloseBlocker(
            case.id, case.control, case.description, event.version,
            event.owner_membership_id, f"{prefix}/{case.id}/history",
        )
        for case, event in rows
        if event.status == "open"
    )


def _monthly_controls(
    session: Session, access: CompanyAccess, basis: Basis
) -> tuple[MonthlyControls, tuple[str, ...]]:
    year = session.scalar(
        select(FiscalPeriod.fiscal_year).where(
            FiscalPeriod.company_id == access.company_id,
            FiscalPeriod.start_date <= basis.end_date,
            FiscalPeriod.end_date >= basis.end_date,
        )
    )
    if year is None:
        return MonthlyControls(), ("monthly_control_period_unavailable",)
    cutoff = purchases.BudgetCutoff.through(basis.end_date)
    budget = _budget_review(session, access, purchases.Scope(year, basis.branch_id), cutoff)
    blockers = (
        _open_blockers(session, access, year, cutoff) if basis.branch_id is None else None
    )
    coverage = []
    if budget is None:
        coverage.append("purchase_budget_scope_unavailable")
    elif budget.approved_limit_irr is None:
        coverage.append("approved_purchase_budget_unavailable")
    if blockers is None:
        coverage.append("close_blocker_scope_unavailable")
    return MonthlyControls(budget, blockers), tuple(coverage)


def review(
    session: Session,
    access: CompanyAccess,
    *,
    as_of: date,
    cadence: Literal["daily", "weekly", "monthly"],
    period: Filters | None,
) -> FinancialReview:
    cash = forecast.forecast(session, access, as_of=as_of)
    coverage = cash.unavailable_sources
    income = None
    monthly_controls = None
    if cadence == "monthly":
        basis = period or month_to_date(session, access, as_of)
        if basis is None:
            coverage += ("income_period_unavailable",)
        else:
            income = standard.run(session, access, "profit-and-loss", basis)
            if income.basis.end_date > as_of:
                raise InvalidInputError(
                    "financial review period extends past the cash cutoff", field_name="as_of"
                )
            monthly_controls, missing = _monthly_controls(session, access, income.basis)
            coverage += missing
    if cash.profile == "manufacturing":
        coverage += ("production_cost_variance", "work_in_progress", "waste_and_capacity")
    return FinancialReview(
        cash.profile,
        cadence,
        cash,
        read(session, access, as_of, cash=cash.opening),
        income,
        coverage,
        commercial_review.build(session, access, cash, income)
        if cash.profile == "commercial"
        else None,
        monthly_controls=monthly_controls,
    )
