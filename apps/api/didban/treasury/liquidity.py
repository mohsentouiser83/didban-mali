"""Approved cash evidence and the operating cash floor (D13)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Final, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import CTE, Subquery

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError, PermissionDeniedError
from didban.ledger.fiscal_carryforward import is_carried_opening
from didban.ledger.journal_inputs import money, required_text
from didban.ledger.ledger_reports import posted_lines_query
from didban.persistence.journal_models import JournalLine, JournalVersion
from didban.persistence.liquidity_models import CashBalanceVerification, OperatingCashFloor
from didban.persistence.master_data_models import MasterDataRecord
from didban.persistence.models import ChartAccountRole, FiscalPeriod
from didban.persistence.reconciliation_models import BankStatementLine, ReconciliationMatch
from didban.reconciliation import reports as reconciliation
from didban.reconciliation.service import active_matches_query
from didban.trade.orders import lock_current_membership

CashKind = Literal["bank_account", "cash_box"]
BalanceStatus = Literal[
    "verified",
    "derived_from_verification",
    "missing_verification",
    "stale_verification",
    "ledger_changed",
    "missing_account_mapping",
    "unsupported_currency",
    "unreconciled_bank_activity",
    "ledger_period_unavailable",
    "restricted_balance_needs_review",
]
_ROLE: Final = {"bank_account": "bank", "cash_box": "cash"}
_RIAL: Final = re.compile(r"-?[0-9]{1,26}")
TEHRAN: Final = ZoneInfo("Asia/Tehran")


@dataclass(frozen=True)
class Floor:
    version: int
    floor_irr: str | None


@dataclass(frozen=True)
class VerificationInput:
    balance_date: date
    version: int
    balance_irr: str
    restricted_irr: str
    evidence: str


@dataclass(frozen=True)
class Verification:
    instrument_id: uuid.UUID
    balance_date: date
    version: int
    balance_irr: str
    restricted_irr: str
    evidence: str
    verified_at: datetime
    verified_by: uuid.UUID


@dataclass(frozen=True)
class CashAccount:
    instrument_id: uuid.UUID
    kind: CashKind
    name: str
    currency_code: str | None
    branch_id: uuid.UUID | None
    active: bool
    verification: Verification | None
    reconciliation_status: reconciliation.StatementStatus | None
    status: BalanceStatus
    current_balance_irr: str | None


@dataclass(frozen=True)
class CashPosition:
    as_of: date
    bank_irr: str | None
    cash_irr: str | None
    restricted_irr: str | None
    usable_irr: str | None
    coverage_limits: tuple[str, ...]
    accounts: tuple[CashAccount, ...]


def _amount(raw: str, field: str, *, signed: bool = False) -> Decimal:
    if not _RIAL.fullmatch(raw) or (not signed and raw.startswith("-")):
        raise InvalidInputError("enter a whole rial amount", field_name=field)
    return Decimal(raw)


def _lock(session: Session, key: str) -> None:
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))


def get_floor(session: Session, access: CompanyAccess) -> Floor:
    access.require("treasury", "view")
    row = session.scalar(
        select(OperatingCashFloor)
        .where(OperatingCashFloor.company_id == access.company_id)
        .order_by(OperatingCashFloor.version.desc())
        .limit(1)
    )
    return (
        Floor(row.version, money(row.floor_irr) if row.floor_irr is not None else None)
        if row
        else Floor(0, None)
    )


def set_floor(
    session: Session, access: CompanyAccess, *, version: int, floor_irr: str | None
) -> Floor:
    access = lock_current_membership(session, access)
    access.require("treasury", "edit")
    access.require("company_settings", "edit")
    amount = _amount(floor_irr, "floor_irr") if floor_irr is not None else None
    _lock(session, f"didban.liquidity.floor:{access.company_id}")
    current = get_floor(session, access)
    if current.version != version:
        raise ConflictError("cash floor version changed", field_name="version")
    normalized = money(amount) if amount is not None else None
    if current.floor_irr == normalized:
        return current
    session.add(
        OperatingCashFloor(
            company_id=access.company_id,
            version=version + 1,
            floor_irr=amount,
            set_by=access.actor.user_id,
        )
    )
    record_audit(
        session, access, event="treasury.cash_floor_updated", detail={"version": version + 1}
    )
    return Floor(version + 1, normalized)


def _accounts(access: CompanyAccess) -> Select:
    query = select(MasterDataRecord).where(
        MasterDataRecord.company_id == access.company_id,
        MasterDataRecord.kind.in_(tuple(_ROLE)),
    )
    if access.branch_scope != "all":
        query = query.where(MasterDataRecord.branch_id.in_(access.branch_ids))
    return query


def _mappings(session: Session, access: CompanyAccess) -> dict[str, uuid.UUID]:
    return dict(
        session.execute(
            select(ChartAccountRole.role, ChartAccountRole.account_id).where(
                ChartAccountRole.company_id == access.company_id,
                ChartAccountRole.role.in_(tuple(_ROLE.values())),
            )
        )
        .tuples()
        .all()
    )


def _period_start(session: Session, company_id: uuid.UUID, day: date) -> date | None:
    return session.scalar(
        select(FiscalPeriod.start_date).where(
            FiscalPeriod.company_id == company_id,
            FiscalPeriod.start_date <= day,
            FiscalPeriod.end_date >= day,
        )
    )


def _ledger_lines(
    access: CompanyAccess,
    start_date: date,
    through_date: date,
    instrument_ids: list[uuid.UUID],
    account_ids: set[uuid.UUID],
) -> Subquery:
    instrument = case(
        (JournalLine.detail1_id.in_(instrument_ids), JournalLine.detail1_id),
        else_=JournalLine.detail2_id,
    )
    amount = case(
        (JournalLine.side == "debit", JournalLine.amount_irr),
        else_=-JournalLine.amount_irr,
    )
    return (
        posted_lines_query(
            select(
                instrument.label("instrument_id"),
                JournalLine.account_id,
                JournalLine.journal_id,
                JournalLine.version,
                JournalLine.position,
                JournalLine.amount_irr,
                amount.label("signed_irr"),
                JournalVersion.document_date,
                is_carried_opening().label("carried_opening"),
            ),
            access,
            through_date,
            include_carried_openings=True,
        )
        .where(
            JournalVersion.document_date >= start_date,
            JournalLine.account_id.in_(account_ids),
            or_(
                JournalLine.detail1_id.in_(instrument_ids),
                JournalLine.detail2_id.in_(instrument_ids),
            ),
        )
        .subquery()
    )


@dataclass(frozen=True)
class _LedgerBalance:
    current: Decimal
    at_verification: Decimal
    unmatched_bank_lines: int


_EMPTY_BALANCE = _LedgerBalance(Decimal(0), Decimal(0), 0)


def _ledger_balances(
    session: Session,
    access: CompanyAccess,
    ledger: Subquery,
    anchors: CTE,
    through_date: date,
    bank_account_id: uuid.UUID | None,
) -> dict[tuple[uuid.UUID, uuid.UUID], _LedgerBalance]:
    line, anchor = ledger.c, anchors.c
    statement, match = BankStatementLine, ReconciliationMatch
    matched_irr = (
        active_matches_query(
            select(func.coalesce(func.sum(match.matched_amount_irr), 0)),
            match.company_id == access.company_id,
            match.journal_id == line.journal_id,
            match.journal_version == line.version,
            match.journal_position == line.position,
            statement.bank_account_id == line.instrument_id,
            statement.value_date > anchor.balance_date,
            statement.value_date <= through_date,
        )
        .join(
            statement,
            and_(statement.company_id == match.company_id, statement.id == match.statement_line_id),
        )
        .correlate(ledger, anchors)
        .scalar_subquery()
    )
    after_anchor = line.document_date > anchor.balance_date
    query = (
        select(
            line.instrument_id,
            line.account_id,
            func.sum(line.signed_irr),
            func.coalesce(
                func.sum(line.signed_irr).filter(line.document_date <= anchor.balance_date), 0
            ),
            func.count().filter(
                line.account_id == bank_account_id, after_anchor, ~line.carried_opening,
                matched_irr != line.amount_irr
            ),
        )
        .join_from(ledger, anchors, anchor.instrument_id == line.instrument_id, isouter=True)
        .group_by(line.instrument_id, line.account_id)
    )
    return {
        (instrument_id, account_id): _LedgerBalance(current, verified, unmatched)
        for instrument_id, account_id, current, verified, unmatched in session.execute(query)
    }


def _verification(row: CashBalanceVerification) -> Verification:
    return Verification(
        row.instrument_id,
        row.balance_date,
        row.version,
        money(row.balance_irr),
        money(row.restricted_irr),
        row.evidence,
        row.verified_at,
        row.verified_by,
    )


def verify_balance(
    session: Session, access: CompanyAccess, *, instrument_id: uuid.UUID, values: VerificationInput
) -> Verification:
    access = lock_current_membership(session, access)
    access.require("treasury", "approve")
    access.require("reports", "view")
    if not access.can("payroll", "view"):
        raise PermissionDeniedError("verifying the cash balance requires the complete ledger scope")
    instrument = session.scalar(_accounts(access).where(MasterDataRecord.id == instrument_id))
    if instrument is None:
        raise NotFoundError("cash instrument not found")
    access.require("bank_accounts" if instrument.kind == "bank_account" else "cashboxes", "view")
    if instrument.currency_code != "IRR":
        raise InvalidInputError("select a rial cash instrument", field_name="instrument_id")
    if values.balance_date > datetime.now(TEHRAN).date():
        raise InvalidInputError(
            "the balance date must not be in the future", field_name="balance_date"
        )
    balance = _amount(values.balance_irr, "balance_irr", signed=True)
    restricted = _amount(values.restricted_irr, "restricted_irr")
    if restricted > max(balance, Decimal(0)):
        raise InvalidInputError("restricted funds exceed the balance", field_name="restricted_irr")
    evidence = required_text(values.evidence, "evidence", maximum=240)
    key = f"didban.liquidity.balance:{access.company_id}:{instrument_id}:{values.balance_date}"
    _lock(session, key)
    row = session.scalar(
        select(CashBalanceVerification)
        .where(
            CashBalanceVerification.company_id == access.company_id,
            CashBalanceVerification.instrument_id == instrument_id,
            CashBalanceVerification.balance_date == values.balance_date,
        )
        .order_by(CashBalanceVerification.version.desc())
        .limit(1)
    )
    if values.version != (row.version if row else 0):
        raise ConflictError("cash balance verification changed", field_name="version")

    account_id = _mappings(session, access).get(_ROLE[instrument.kind])
    if account_id is None:
        raise InvalidInputError("configure the cash ledger account", field_name="instrument_id")
    start_date = _period_start(session, access.company_id, values.balance_date)
    if start_date is None:
        raise InvalidInputError(
            "configure the fiscal period for the balance date", field_name="balance_date"
        )
    lines = _ledger_lines(access, start_date, values.balance_date, [instrument_id], {account_id})
    ledger_balance = session.scalar(select(func.coalesce(func.sum(lines.c.signed_irr), 0)))
    if ledger_balance != balance:
        raise InvalidInputError(
            "the evidence does not agree with the posted ledger", field_name="balance_irr"
        )
    saved = CashBalanceVerification(
        company_id=access.company_id,
        instrument_id=instrument_id,
        instrument_kind=instrument.kind,
        balance_date=values.balance_date,
        version=values.version + 1,
        account_id=account_id,
        balance_irr=balance,
        restricted_irr=restricted,
        evidence=evidence,
        verified_by=access.actor.user_id,
    )
    session.add(saved)
    session.flush()
    record_audit(
        session,
        access,
        event="treasury.cash_balance_verified",
        detail={
            "instrument_id": str(instrument_id),
            "balance_date": values.balance_date.isoformat(),
            "version": saved.version,
        },
    )
    return _verification(saved)


def _status(
    instrument: MasterDataRecord,
    anchor: CashBalanceVerification | None,
    as_of: date,
    start_date: date | None,
    account_id: uuid.UUID | None,
    ledger: _LedgerBalance,
    bank_status: reconciliation.StatementStatus | None,
) -> BalanceStatus:
    if instrument.currency_code != "IRR" or account_id is None:
        return (
            "unsupported_currency"
            if instrument.currency_code != "IRR"
            else "missing_account_mapping"
        )
    if start_date is None or anchor is None or anchor.balance_date < start_date:
        if start_date is None:
            return "ledger_period_unavailable"
        return "missing_verification" if anchor is None else "stale_verification"
    if anchor.account_id != account_id or anchor.balance_irr != ledger.at_verification:
        return "ledger_changed"
    unreconciled = bank_status == "open_items" or ledger.unmatched_bank_lines > 0
    if unreconciled or anchor.restricted_irr > max(ledger.current, Decimal(0)):
        return "unreconciled_bank_activity" if unreconciled else "restricted_balance_needs_review"
    return "verified" if anchor.balance_date == as_of else "derived_from_verification"


def cash_position(
    session: Session, access: CompanyAccess, *, as_of: date,
    instrument_ids: set[uuid.UUID] | None = None,
) -> CashPosition:
    for module in ("treasury", "reports", "reconciliation", "bank_accounts", "cashboxes"):
        access.require(module, "view")
    query = _accounts(access)
    if instrument_ids is not None:
        query = query.where(MasterDataRecord.id.in_(instrument_ids))
    instruments = session.scalars(
        query.order_by(MasterDataRecord.kind, MasterDataRecord.code)
    ).all()
    bindings = _mappings(session, access)
    ids = [row.id for row in instruments]
    anchor = CashBalanceVerification
    latest = (
        select(anchor)
        .distinct(anchor.instrument_id)
        .where(
            anchor.company_id == access.company_id,
            anchor.instrument_id.in_(ids),
            anchor.balance_date <= as_of,
        )
        .order_by(anchor.instrument_id, anchor.balance_date.desc(), anchor.version.desc())
    )
    anchors = {row.instrument_id: row for row in session.scalars(latest)}
    start_date = _period_start(session, access.company_id, as_of)
    ledger = {}
    if start_date is not None and ids and bindings:
        lines = _ledger_lines(access, start_date, as_of, ids, set(bindings.values()))
        ledger = _ledger_balances(
            session,
            access,
            lines,
            latest.cte("latest_cash_verification"),
            as_of,
            bindings.get("bank"),
        )
    bank_status = {
        row.bank_account_id: row.statement_status
        for row in reconciliation.bank_account_status(
            session, access, through_value_date=as_of
        ).accounts
    }
    accounts = []
    banks = cash = restricted = 0
    limits: set[str] = set()
    for instrument in instruments:
        verification = anchors.get(instrument.id)
        account_id = bindings.get(_ROLE[instrument.kind])
        value = ledger.get((instrument.id, account_id), _EMPTY_BALANCE)
        if not instrument.is_active and not value.current and verification is None:
            continue
        review = bank_status.get(instrument.id)
        status = _status(instrument, verification, as_of, start_date, account_id, value, review)
        confirmed = status in {"verified", "derived_from_verification"}
        accounts.append(
            CashAccount(
                instrument.id,
                instrument.kind,
                instrument.name,
                instrument.currency_code,
                instrument.branch_id,
                instrument.is_active,
                _verification(verification) if verification is not None else None,
                review,
                status,
                money(value.current) if confirmed else None,
            )
        )
        if not confirmed:
            limits.add(status)
        else:
            if instrument.kind == "bank_account":
                banks += int(value.current)
            else:
                cash += int(value.current)
            restricted += int(verification.restricted_irr)
    if not accounts:
        limits.add("no_cash_accounts")
    if access.branch_scope != "all":
        limits.add("branch_scope")
    if not access.can("payroll", "view"):
        limits.add("confidential_scope")
    return CashPosition(
        as_of,
        None if limits else money(banks),
        None if limits else money(cash),
        None if limits else money(restricted),
        None if limits else money(banks + cash - restricted),
        tuple(sorted(limits)),
        tuple(accounts),
    )
