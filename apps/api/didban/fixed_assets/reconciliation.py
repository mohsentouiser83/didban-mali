"""Reconcile recognized asset cost and accumulated depreciation to the fiscal ledger."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import case, func, literal, select, union, union_all
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import InvalidInputError
from didban.fixed_assets.depreciation import posted_amount_query
from didban.ledger.journal_inputs import money
from didban.ledger.ledger_reports import posted_lines_query
from didban.persistence.fixed_asset_models import (
    FixedAsset,
    FixedAssetCategory,
    FixedAssetImpairment,
    FixedAssetRetirement,
)
from didban.persistence.journal_models import Journal, JournalLine, JournalVersion
from didban.persistence.models import ChartAccount, FiscalPeriod

Control = Literal["cost", "accumulated_depreciation", "impairment"]


@dataclass(frozen=True)
class AccountComparison:
    account_id: uuid.UUID
    account_code: str
    account_title: str
    control: Control
    register_irr: str
    ledger_irr: str
    difference_irr: str


@dataclass(frozen=True)
class AssetReconciliation:
    through_date: date
    fiscal_start_date: date
    coverage_limits: tuple[str, ...]
    differences: int
    accounts: tuple[AccountComparison, ...]


def reconciliation(
    session: Session,
    access: CompanyAccess,
    through_date: date,
) -> AssetReconciliation:
    access.require("asset_reconciliation", "view")
    access.require("reports", "view")
    start = session.scalar(
        select(FiscalPeriod.start_date).where(
            FiscalPeriod.company_id == access.company_id,
            FiscalPeriod.start_date <= through_date,
            FiscalPeriod.end_date >= through_date,
        )
    )
    if start is None:
        raise InvalidInputError(
            "select a cutoff in a configured fiscal period", field_name="through_date"
        )

    category = FixedAssetCategory
    company = access.company_id
    row, assessment = FixedAsset, FixedAssetImpairment
    impairments = (
        select(assessment)
        .join(row, (row.company_id == assessment.company_id) & (row.id == assessment.asset_id))
        .where(assessment.company_id == company, assessment.effective_on <= through_date)
    )
    if access.branch_scope != "all":
        impairments = impairments.where(row.branch_id.in_(access.branch_ids))
    impairment_history = impairments.subquery()
    control = union(
        select(
            category.cost_account_id.label("account_id"), literal("cost").label("control")
        ).where(category.company_id == company),
        select(category.accumulated_account_id, literal("accumulated_depreciation")).where(
            category.company_id == company, category.accumulated_account_id.is_not(None)
        ),
        select(impairment_history.c.contra_account_id, literal("impairment")),
    ).cte("asset_control_accounts")

    history = posted_amount_query()
    depreciation = (
        select(history.c.asset_id, func.sum(history.c.amount).label("total"))
        .where(history.c.company_id == company, history.c.document_date <= through_date)
        .group_by(history.c.asset_id)
        .subquery()
    )
    retired = (
        select(1)
        .select_from(FixedAssetRetirement)
        .join(
            Journal,
            (Journal.company_id == FixedAssetRetirement.company_id)
            & (Journal.fixed_asset_retirement_id == FixedAssetRetirement.id),
        )
        .where(
            FixedAssetRetirement.company_id == company,
            FixedAssetRetirement.asset_id == row.id,
            FixedAssetRetirement.retired_on <= through_date,
            Journal.posted_at.is_not(None),
        )
        .correlate(row)
        .exists()
    )
    base = (
        select(
            row.id.label("asset_id"),
            category.cost_account_id,
            category.accumulated_account_id,
            row.cost_irr,
            (row.opening_accumulated_irr + func.coalesce(depreciation.c.total, 0)).label(
                "accumulated"
            ),
        )
        .join(category, category.id == row.category_id)
        .outerjoin(depreciation, depreciation.c.asset_id == row.id)
        .where(
            row.company_id == company,
            category.company_id == company,
            row.recognized_on <= through_date,
            ~retired,
        )
    )
    if access.branch_scope != "all":
        base = base.where(row.branch_id.in_(access.branch_ids))
    balances = base.cte("asset_register_balances")
    register = union_all(
        select(balances.c.cost_account_id.label("account_id"), balances.c.cost_irr.label("amount")),
        select(balances.c.accumulated_account_id, -balances.c.accumulated).where(
            balances.c.accumulated_account_id.is_not(None)
        ),
        select(impairment_history.c.contra_account_id, -impairment_history.c.change_irr)
        .join(balances, balances.c.asset_id == impairment_history.c.asset_id),
    ).subquery()
    registered = (
        select(
            register.c.account_id,
            func.sum(register.c.amount).label("total"),
        )
        .group_by(register.c.account_id)
        .subquery()
    )
    signed = case(
        (JournalLine.side == "debit", JournalLine.amount_irr), else_=-JournalLine.amount_irr
    )
    ledger = (
        posted_lines_query(
            select(JournalLine.account_id, func.sum(signed).label("total")), access, through_date,
            include_carried_openings=True,
        )
        .where(
            JournalVersion.document_date >= start,
            JournalLine.account_id.in_(select(control.c.account_id)),
        )
        .group_by(JournalLine.account_id)
        .subquery()
    )
    query = (
        select(
            control.c.account_id,
            ChartAccount.code,
            ChartAccount.title,
            control.c.control,
            func.coalesce(registered.c.total, 0),
            func.coalesce(ledger.c.total, 0),
        )
        .join_from(control, ChartAccount, ChartAccount.id == control.c.account_id)
        .outerjoin(registered, registered.c.account_id == control.c.account_id)
        .outerjoin(ledger, ledger.c.account_id == control.c.account_id)
        .order_by(ChartAccount.code, control.c.control)
    )
    limits = []
    if access.branch_scope != "all":
        limits.append("branch_scope")
    if not access.can("payroll", "view"):
        limits.append("confidential_scope")
    accounts = []
    differences = 0
    for account_id, code, title, kind, registered_total, ledger_total in session.execute(query):
        sign = 1 if kind == "cost" else -1
        expected, actual = sign * int(registered_total), sign * int(ledger_total)
        differences += expected != actual
        accounts.append(
            AccountComparison(
                account_id,
                code,
                title,
                kind,
                money(expected),
                money(actual),
                money(expected - actual),
            )
        )
    return AssetReconciliation(through_date, start, tuple(limits), differences, tuple(accounts))
