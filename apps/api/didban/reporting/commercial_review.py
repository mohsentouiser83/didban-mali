"""Reconciled commercial margin and working-capital facts for financial review."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.ledger.ledger_reports import Filters
from didban.reporting import delivery_margin, margin_variance, operational, standard
from didban.treasury import forecast

Direction = Literal["receivables-aging", "payables-aging"]


@dataclass(frozen=True)
class ReviewMeasure:
    key: str
    amount_irr: str | None
    basis: str
    source_path: str | None
    source_version: str | None
    coverage_limits: tuple[str, ...]


@dataclass(frozen=True)
class MarginDriver:
    account_id: uuid.UUID
    account_code: str
    label: str
    contribution_irr: str
    evidence_path: str


@dataclass(frozen=True)
class Margin:
    revenue_irr: str
    cost_of_sales_irr: str
    gross_profit_irr: str
    drivers: tuple[MarginDriver, ...]
    report_source_version: str
    coverage_limits: tuple[str, ...]


@dataclass(frozen=True)
class MarginBasis:
    start_date: date
    end_date: date
    source_path: str
    margin: Margin


@dataclass(frozen=True)
class MarginChange:
    account_id: uuid.UUID
    account_code: str
    label: str
    comparison_irr: str | None
    current_irr: str | None
    contribution_irr: str | None
    comparison_evidence: str | None
    current_evidence: str | None


@dataclass(frozen=True)
class MarginComparison:
    current: MarginBasis
    comparison: MarginBasis
    revenue_change_irr: str | None
    cost_of_sales_change_irr: str | None
    gross_profit_change_irr: str | None
    changes: tuple[MarginChange, ...]
    coverage_limits: tuple[str, ...]
    delivery_variance_path: str | None = None
    policy_version: int = 1


@dataclass(frozen=True)
class ReviewAction:
    code: str
    action: str
    expected_date: date | None
    amount_irr: str | None
    reference: str
    source_path: str


@dataclass(frozen=True)
class CommercialReview:
    margin: Margin | None
    working_capital: tuple[ReviewMeasure, ...]
    actions: tuple[ReviewAction, ...]
    idle_stock_path: str | None = None


def report_url(access: CompanyAccess, report: standard.Report) -> str:
    branch_id = report.basis.branch_id
    filters = {
        "start_date": report.basis.start_date,
        "end_date": report.basis.end_date,
        "source_version": report.source_version,
        **({"branch_id": branch_id} if branch_id else {}),
    }
    return f"/api/companies/{access.company_id}/standard-reports/{report.kind}?{urlencode(filters)}"


def margin(access: CompanyAccess, report: standard.Report) -> Margin:
    path, query = report_url(access, report).split("?", 1)
    drivers = []
    for section in report.sections[1:]:
        for row in section.rows:
            if row.account_id is None or row.reference is None or row.change_irr is None:
                continue
            if row.reference.startswith(("6", "7")):
                drivers.append(
                    MarginDriver(
                        row.account_id,
                        row.reference,
                        row.label,
                        row.change_irr,
                        f"{path}/accounts/{row.account_id}/evidence?{query}",
                    )
                )
    revenue = sum(int(row.contribution_irr) for row in drivers if row.account_code.startswith("6"))
    costs_signed = sum(
        int(row.contribution_irr) for row in drivers if row.account_code.startswith("7")
    )
    return Margin(
        str(revenue),
        str(-costs_signed),
        str(revenue + costs_signed),
        tuple(sorted(drivers, key=lambda row: (-abs(int(row.contribution_irr)), row.account_code))),
        report.source_version,
        tuple(item.code for item in report.coverage),
    )


def compare_margin(
    session: Session, access: CompanyAccess, current_filters: Filters, comparison_filters: Filters
) -> MarginComparison:
    current, previous = (
        standard.run(session, access, "profit-and-loss", filters)
        for filters in (current_filters, comparison_filters)
    )
    current_margin, prior_margin = margin(access, current), margin(access, previous)
    current_covered = "missing_period" not in current_margin.coverage_limits
    prior_covered = "missing_period" not in prior_margin.coverage_limits
    limits = tuple(dict.fromkeys((*current_margin.coverage_limits, *prior_margin.coverage_limits)))
    if current.basis.end_date - current.basis.start_date != (
        previous.basis.end_date - previous.basis.start_date
    ):
        limits += ("different_period_durations",)
    limits += ("price_volume_mix_not_attributed",)

    def difference(left: str | None, right: str | None) -> str | None:
        return (
            str(int(left) - int(right))
            if current_covered and prior_covered and left is not None and right is not None
            else None
        )

    prior_by_id = {row.account_id: row for row in prior_margin.drivers}
    current_by_id = {row.account_id: row for row in current_margin.drivers}
    accounts = prior_by_id | current_by_id
    changes = []
    for account_id, row in accounts.items():
        old, new = prior_by_id.get(account_id), current_by_id.get(account_id)
        prior_amount = old.contribution_irr if old else ("0" if prior_covered else None)
        current_amount = new.contribution_irr if new else ("0" if current_covered else None)
        changes.append(
            MarginChange(
                account_id,
                row.account_code,
                row.label,
                prior_amount,
                current_amount,
                difference(current_amount, prior_amount),
                old.evidence_path if old else None,
                new.evidence_path if new else None,
            )
        )
    return MarginComparison(
        MarginBasis(
            current.basis.start_date,
            current.basis.end_date,
            report_url(access, current),
            current_margin,
        ),
        MarginBasis(
            previous.basis.start_date,
            previous.basis.end_date,
            report_url(access, previous),
            prior_margin,
        ),
        difference(current_margin.revenue_irr, prior_margin.revenue_irr),
        difference(current_margin.cost_of_sales_irr, prior_margin.cost_of_sales_irr),
        difference(current_margin.gross_profit_irr, prior_margin.gross_profit_irr),
        tuple(
            sorted(
                changes, key=lambda row: (-abs(int(row.contribution_irr or 0)), row.account_code)
            )
        ),
        limits,
        margin_variance.analysis_path(access, current.basis, previous.basis)
        if delivery_margin.available(session, access)
        else None,
    )


def _working_capital(
    session: Session,
    access: CompanyAccess,
    as_of: date,
) -> tuple[ReviewMeasure, ...]:
    kinds: dict[Direction | Literal["stock-valuation"], tuple[str, str]] = {
        "receivables-aging": ("open_receivables", "posted_open_invoice_balance"),
        "payables-aging": ("open_payables", "posted_open_invoice_balance"),
        "stock-valuation": ("owned_stock_gross_value", "owned_recorded_stock_at_cost"),
    }
    measures = []
    for kind, (name, basis) in kinds.items():
        if not all(access.can(module, "view") for module in operational.MODULES[kind]):
            measures.append(
                ReviewMeasure(name, None, basis, None, None, ("source_scope_unavailable",))
            )
            continue
        result = standard.run(session, access, kind, Filters(None, as_of, as_of, None))
        amounts = [row.closing_irr for row in result.sections[0].rows] if result.sections else []
        amount = (
            str(sum(int(value) for value in amounts if value is not None))
            if amounts and all(value is not None for value in amounts)
            else None
        )
        measures.append(
            ReviewMeasure(
                name,
                amount,
                basis,
                report_url(access, result),
                result.source_version,
                tuple(item.code for item in result.coverage),
            )
        )
    return tuple(measures)


def _actions(access: CompanyAccess, cash: forecast.CashForecast) -> tuple[ReviewAction, ...]:
    liquidity_url = f"/api/companies/{access.company_id}/liquidity/forecast?as_of={cash.as_of}"
    actions = []
    first_floor = cash.baseline.first_floor_shortfall
    if first_floor:
        actions.append(
            ReviewAction(
                "review_operating_floor",
                "کسری نسبت به حداقل نقد عملیاتی را در گردش همان روز بررسی کنید.",
                first_floor.day,
                first_floor.amount_irr,
                "operating_cash_floor",
                liquidity_url,
            )
        )
    first_negative = cash.baseline.first_negative_cash
    if first_negative:
        actions.append(
            ReviewAction(
                "review_negative_cash",
                "دریافت‌ها و پرداخت‌های روز کسری نقد را بررسی کنید.",  # noqa: RUF001
                first_negative.day,
                first_negative.amount_irr,
                "negative_cash",
                liquidity_url,
            )
        )
    for driver in cash.baseline.unknown_drivers:
        actions.append(
            ReviewAction(
                driver.missing or "review_cash_driver",
                "مبنای مبلغ یا تاریخ این تعهد را در پیش‌بینی بررسی کنید.",
                driver.due_date,
                driver.amount_irr,
                str(driver.source_id),
                liquidity_url,
            )
        )
    return tuple(actions)


def build(
    session: Session,
    access: CompanyAccess,
    cash: forecast.CashForecast,
    income: standard.Report | None,
) -> CommercialReview:
    return CommercialReview(
        margin(access, income) if income else None,
        _working_capital(session, access, cash.as_of),
        _actions(access, cash),
        (
            f"/api/companies/{access.company_id}/financial-review/idle-stock?as_of={cash.as_of}"
            if access.can("inventory", "view")
            else None
        ),
    )
