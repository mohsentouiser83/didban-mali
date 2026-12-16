"""Rial management statements for the D25 chart at a fixed fiscal cutoff."""

from __future__ import annotations

import uuid
from dataclasses import asdict

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError
from didban.ledger import ledger_reports
from didban.ledger.fiscal_carryforward import PROFIT_LOSS_GROUPS
from didban.persistence.journal_models import JournalLine, JournalVersion
from didban.persistence.models import ChartAccountRole, FiscalPeriod

STATEMENT_BASIS = "d25_closed_year_management_v1"


def _position(rows: list[ledger_reports.TrialRow], *, opening: bool) -> dict:
    groups = dict.fromkeys("12345678", 0)
    for row in rows:
        group = row.account_code[0]
        if group not in groups:
            continue
        if opening:
            balance = int(row.opening_debit_irr) - int(row.opening_credit_irr)
        else:
            balance = int(row.closing_debit_irr) - int(row.closing_credit_irr)
        groups[group] += balance
    assets = groups["1"] + groups["2"]
    liabilities = -groups["3"] - groups["4"]
    booked_equity = -groups["5"]
    unclosed_result = -groups["6"] - groups["7"] - groups["8"]
    equity = booked_equity + unclosed_result
    if assets != liabilities + equity:
        raise ConflictError("the captured financial position does not balance")
    return {
        "current_assets_irr": str(groups["1"]),
        "noncurrent_assets_irr": str(groups["2"]),
        "total_assets_irr": str(assets),
        "current_liabilities_irr": str(-groups["3"]),
        "noncurrent_liabilities_irr": str(-groups["4"]),
        "total_liabilities_irr": str(liabilities),
        "booked_equity_irr": str(booked_equity),
        "unclosed_result_irr": str(unclosed_result),
        "total_equity_irr": str(equity),
    }


def _profit_loss(
    session: Session,
    access: CompanyAccess,
    period: FiscalPeriod,
    rows: list[ledger_reports.TrialRow],
    closing_ids: set[uuid.UUID],
) -> dict:
    line = JournalLine
    signed = func.sum(case((line.side == "credit", line.amount_irr), else_=-line.amount_irr))
    query = (
        ledger_reports.posted_lines_query(
            select(line.account_id, signed),
            access,
            period.end_date,
        )
        .where(
            JournalVersion.fiscal_year == period.fiscal_year,
            JournalVersion.is_opening.is_(False),
            line.journal_id.not_in(closing_ids),
            func.left(line.account_code, 1).in_(PROFIT_LOSS_GROUPS),
        )
        .group_by(line.account_id)
    )
    amounts = dict(session.execute(query).all())
    groups = dict.fromkeys(PROFIT_LOSS_GROUPS, 0)
    accounts = []
    for row in rows:
        group = row.account_code[0]
        if group not in groups or row.account_id not in amounts:
            continue
        value = int(amounts[row.account_id])
        groups[group] += value
        accounts.append(
            {
                "account_id": str(row.account_id),
                "account_code": row.account_code,
                "account_title": row.account_title,
                "contribution_to_profit_irr": str(value),
            }
        )
    return {
        "revenue_irr": str(groups["6"]),
        "cost_of_sales_irr": str(-groups["7"]),
        "gross_profit_irr": str(groups["6"] + groups["7"]),
        "net_expenses_irr": str(-groups["8"]),
        "profit_or_loss_irr": str(sum(groups.values())),
        "accounts": accounts,
    }


def _cash_rollforward(
    session: Session,
    access: CompanyAccess,
    rows: list[ledger_reports.TrialRow],
) -> dict:
    roles = tuple(
        session.scalars(
            select(ChartAccountRole)
            .where(
                ChartAccountRole.company_id == access.company_id,
                ChartAccountRole.role.in_(("cash", "bank")),
            )
            .order_by(ChartAccountRole.role)
        )
    )
    cash_ids = {row.account_id for row in roles}
    accounts = [row for row in rows if row.account_id in cash_ids]
    opening = sum(int(row.opening_debit_irr) - int(row.opening_credit_irr) for row in accounts)
    closing = sum(int(row.closing_debit_irr) - int(row.closing_credit_irr) for row in accounts)
    complete_mapping = {row.role for row in roles} == {"cash", "bank"}
    return {
        "opening_irr": str(opening) if complete_mapping else None,
        "change_irr": str(closing - opening) if complete_mapping else None,
        "closing_irr": str(closing) if complete_mapping else None,
        "mappings": [
            {"role": item.role, "account_id": str(item.account_id), "version": item.version}
            for item in roles
        ],
        "coverage_limits": [] if complete_mapping else ["missing_cash_or_bank_mapping"],
    }


def generate(
    session: Session,
    access: CompanyAccess,
    period: FiscalPeriod,
    closing_ids: set[uuid.UUID],
) -> dict:
    trial = ledger_reports.trial_balance(
        session,
        access,
        ledger_reports.Filters(period.fiscal_year, None, None, None),
    )
    if trial.basis.coverage_limited:
        raise ConflictError("the fiscal report requires complete company ledger access")
    opening = _position(trial.rows, opening=True)
    closing = _position(trial.rows, opening=False)
    return {
        "basis": STATEMENT_BASIS,
        "unit": "IRR",
        "settings_version": trial.basis.settings_version,
        "trial_balance": [{**asdict(row), "account_id": str(row.account_id)} for row in trial.rows],
        "financial_position": {"opening": opening, "closing": closing},
        "profit_and_loss": _profit_loss(session, access, period, trial.rows, closing_ids),
        "equity_rollforward": {
            "opening_irr": opening["total_equity_irr"],
            "closing_irr": closing["total_equity_irr"],
            "change_irr": str(int(closing["total_equity_irr"]) - int(opening["total_equity_irr"])),
            "account_ids": [
                str(row.account_id) for row in trial.rows if row.account_code.startswith("5")
            ],
        },
        "cash_and_bank_rollforward": _cash_rollforward(session, access, trial.rows),
    }
