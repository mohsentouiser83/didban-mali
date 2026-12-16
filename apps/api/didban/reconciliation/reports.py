"""Bank statement review by account for the daily liquidity workflow."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import and_, func, select, true
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import NotFoundError
from didban.ledger.journal_inputs import money
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.reconciliation_models import BankStatementLine, ReconciliationMatch
from didban.reconciliation.service import (
    OPEN_STATEMENT_STATUSES,
    active_match_total,
    bank_account_scope,
)

StatementStatus = Literal[
    "unsupported_currency",
    "no_statement_lines",
    "open_items",
    "explained_items",
    "recorded_lines_matched",
]
BalanceLimitation = Literal["missing_verified_balance_anchor", "unsupported_currency"]


@dataclass(frozen=True)
class DirectionalAmounts:
    deposits_irr: str
    withdrawals_irr: str


@dataclass(frozen=True)
class StatementActivity:
    first_value_date: date
    last_value_date: date
    oldest_open_value_date: date | None
    line_count: int
    matched_line_count: int
    partial_line_count: int
    unmatched_line_count: int
    explained_line_count: int
    recorded: DirectionalAmounts
    matched: DirectionalAmounts
    open: DirectionalAmounts
    explained: DirectionalAmounts


@dataclass(frozen=True)
class BankAccountStatus:
    bank_account_id: uuid.UUID
    code: str
    name: str
    branch_id: uuid.UUID | None
    currency_code: str | None
    is_active: bool
    statement_status: StatementStatus
    statement_activity: StatementActivity | None
    balance_limitation: BalanceLimitation
    verified_balance_irr: str | None = None
    verified_balance_date: date | None = None


@dataclass(frozen=True)
class BankAccountStatusReport:
    through_value_date: date
    accounts: tuple[BankAccountStatus, ...]


def _statement_status(
    currency_code: str | None, activity: StatementActivity | None
) -> StatementStatus:
    if currency_code != "IRR":
        return "unsupported_currency"
    if activity is None:
        return "no_statement_lines"
    if activity.oldest_open_value_date is not None:
        return "open_items"
    if activity.explained_line_count:
        return "explained_items"
    return "recorded_lines_matched"


def bank_account_status(
    session: Session,
    access: CompanyAccess,
    *,
    through_value_date: date,
    bank_account_id: uuid.UUID | None = None,
) -> BankAccountStatusReport:
    """Summarize recorded activity with current review decisions and a bank value-date limit."""
    access.require("reconciliation", "view")
    access.require("bank_accounts", "view")
    matches = (
        active_match_total(
            ReconciliationMatch.company_id == BankStatementLine.company_id,
            ReconciliationMatch.statement_line_id == BankStatementLine.id,
        )
        .correlate(BankStatementLine)
        .lateral("statement_matches")
    )
    status = BankStatementLine.status
    open_items = status.in_(OPEN_STATEMENT_STATUSES)
    is_deposit = BankStatementLine.amount_irr > 0
    is_withdrawal = BankStatementLine.amount_irr < 0
    amount = func.abs(BankStatementLine.amount_irr)
    matched = matches.c.matched_irr
    explained = status == "explained"
    query = (
        select(
            MasterDataRecord,
            func.min(BankStatementLine.value_date).label("first_value_date"),
            func.max(BankStatementLine.value_date).label("last_value_date"),
            func.min(BankStatementLine.value_date).filter(open_items).label("oldest_open_value_date"),
            func.count(BankStatementLine.id).label("line_count"),
            func.count().filter(status == "matched").label("matched_line_count"),
            func.count().filter(status == "partial").label("partial_line_count"),
            func.count().filter(status == "unmatched").label("unmatched_line_count"),
            func.count().filter(explained).label("explained_line_count"),
            func.coalesce(func.sum(amount).filter(is_deposit), 0).label("recorded_deposits"),
            func.coalesce(func.sum(amount).filter(is_withdrawal), 0).label("recorded_withdrawals"),
            func.coalesce(func.sum(matched).filter(is_deposit), 0).label("matched_deposits"),
            func.coalesce(func.sum(matched).filter(is_withdrawal), 0).label("matched_withdrawals"),
            func.coalesce(func.sum(amount - matched).filter(open_items, is_deposit), 0)
            .label("open_deposits"),
            func.coalesce(func.sum(amount - matched).filter(open_items, is_withdrawal), 0)
            .label("open_withdrawals"),
            func.coalesce(func.sum(amount).filter(explained, is_deposit), 0)
            .label("explained_deposits"),
            func.coalesce(func.sum(amount).filter(explained, is_withdrawal), 0)
            .label("explained_withdrawals"),
        )
        .select_from(MasterDataRecord)
        .outerjoin(
            BankStatementLine,
            and_(
                BankStatementLine.company_id == MasterDataRecord.company_id,
                BankStatementLine.bank_account_id == MasterDataRecord.id,
                BankStatementLine.value_date <= through_value_date,
                MasterDataRecord.currency_code == "IRR",
            ),
        )
        .outerjoin(matches, true())
        .where(*bank_account_scope(access))
        .group_by(MasterDataRecord.id)
        .order_by(MasterDataRecord.code, MasterDataRecord.id)
    )
    if bank_account_id is not None:
        query = query.where(MasterDataRecord.id == bank_account_id)
    accounts: list[BankAccountStatus] = []
    for row in session.execute(query):
        account: MasterDataRecord = row[0]
        activity = (
            StatementActivity(
                first_value_date=row.first_value_date,
                last_value_date=row.last_value_date,
                oldest_open_value_date=row.oldest_open_value_date,
                line_count=row.line_count,
                matched_line_count=row.matched_line_count,
                partial_line_count=row.partial_line_count,
                unmatched_line_count=row.unmatched_line_count,
                explained_line_count=row.explained_line_count,
                recorded=DirectionalAmounts(
                    money(row.recorded_deposits), money(row.recorded_withdrawals)
                ),
                matched=DirectionalAmounts(
                    money(row.matched_deposits), money(row.matched_withdrawals)
                ),
                open=DirectionalAmounts(money(row.open_deposits), money(row.open_withdrawals)),
                explained=DirectionalAmounts(
                    money(row.explained_deposits), money(row.explained_withdrawals)
                ),
            )
            if row.line_count
            else None
        )
        accounts.append(
            BankAccountStatus(
                bank_account_id=account.id,
                code=account.code,
                name=account.name,
                branch_id=account.branch_id,
                currency_code=account.currency_code,
                is_active=account.is_active,
                statement_status=_statement_status(account.currency_code, activity),
                statement_activity=activity,
                balance_limitation=(
                    "missing_verified_balance_anchor"
                    if account.currency_code == "IRR"
                    else "unsupported_currency"
                ),
            )
        )
    if bank_account_id is not None and not accounts:
        raise NotFoundError("bank account not found")
    return BankAccountStatusReport(through_value_date, tuple(accounts))
