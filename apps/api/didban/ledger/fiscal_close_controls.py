"""Live year-end reconciliation controls and their evidence limits."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, PermissionDeniedError
from didban.fixed_assets import reconciliation as assets
from didban.ledger import fiscal_carryforward, fiscal_close_cases, fiscal_interim_controls
from didban.ledger.fiscal_close_cases import Control
from didban.ledger.journal_inputs import Side, digest, money
from didban.ledger.journals import current_revision_join
from didban.persistence.journal_models import Journal, JournalVersion
from didban.reconciliation import counterparties, inventory
from didban.tax import vat_reconciliation
from didban.treasury import liquidity

State = Literal["matched", "differences", "no_activity", "attention", "incomplete"]


@dataclass(frozen=True, slots=True)
class Check:
    control: Control
    status: State
    open_items: int | None = None
    ledger_irr: str | None = None
    subledger_irr: str | None = None
    difference_irr: str | None = None
    coverage_limits: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Readiness:
    fiscal_year: int
    through_date: date
    period_version: int
    period_locked: bool
    controls: tuple[Check, ...]


def _financial_check(
    control: Control,
    report: inventory.InventoryReconciliation | counterparties.CounterpartyReconciliation,
) -> Check:
    state: State = "incomplete" if report.ledger_irr is None else report.status
    subledger = (
        report.stock_irr
        if isinstance(report, inventory.InventoryReconciliation)
        else report.subledger_irr
    )
    return Check(
        control,
        state,
        report.discrepancy_count,
        report.ledger_irr,
        subledger,
        report.difference_irr,
        report.coverage_limits,
        tuple(map(str, report.control_account_ids)),
    )


def _asset_check(session: Session, access: CompanyAccess, cutoff: date) -> Check:
    report = assets.reconciliation(session, access, cutoff)
    return Check(
        "fixed_assets",
        "differences" if report.differences else "matched" if report.accounts else "no_activity",
        report.differences,
        coverage_limits=report.coverage_limits,
        evidence_ids=tuple(str(account.account_id) for account in report.accounts),
    )


def _tax_check(session: Session, access: CompanyAccess, cutoff: date) -> Check:
    report = vat_reconciliation.report(session, access, cutoff)
    input_vat, output_vat = report.controls
    ledger = int(output_vat.ledger_irr) - int(input_vat.ledger_irr)
    source = int(output_vat.source_irr) - int(input_vat.source_irr)
    evidence = (*input_vat.account_ids, *output_vat.account_ids)
    return Check(
        "tax", report.status, ledger_irr=str(ledger), subledger_irr=str(source),
        difference_irr=str(ledger - source),
        coverage_limits=("vat_only", "statutory_filing_evidence"),
        evidence_ids=tuple(map(str, evidence)),
    )


def _balance_check(
    session: Session,
    access: CompanyAccess,
    cutoff: date,
    control: Control,
    side: Side,
    expected: Decimal,
    *,
    open_items: int = 0,
    role: str | None = None,
) -> Check:
    ledger, identities = fiscal_interim_controls.control_balance(
        session, access, cutoff, role or control, side
    )
    if ledger is None:
        return Check(
            control,
            "incomplete" if expected else "no_activity",
            open_items,
            subledger_irr=money(expected),
            coverage_limits=("missing_control_account",) if expected else (),
        )
    difference = Decimal(int(expected) - int(ledger))
    state: State = (
        "differences" if difference else "attention" if expected or open_items else "matched"
    )
    return Check(
        control,
        state,
        open_items,
        money(ledger),
        money(expected),
        money(difference),
        evidence_ids=identities,
    )


def _cash_checks(session: Session, access: CompanyAccess, cutoff: date) -> tuple[Check, Check]:
    try:
        position = liquidity.cash_position(session, access, as_of=cutoff)
    except PermissionDeniedError:
        return (
            Check("bank", "incomplete", coverage_limits=("permission_scope",)),
            Check("cash", "incomplete", coverage_limits=("permission_scope",)),
        )
    checks: list[Check] = []
    for control, kind in (("bank", "bank_account"), ("cash", "cash_box")):
        instruments = [row for row in position.accounts if row.kind == kind]
        outstanding = [row for row in instruments if row.status != "verified"]
        status: State = "attention" if outstanding else "matched" if instruments else "no_activity"
        checks.append(
            Check(
                control,
                status,
                len(outstanding),
                coverage_limits=tuple(sorted({row.status for row in outstanding})),
                evidence_ids=tuple(str(row.instrument_id) for row in outstanding),
            )
        )
    return checks[0], checks[1]


def _corrections(session: Session, access: CompanyAccess, start: date, cutoff: date) -> Check:
    effective = aliased(Journal)
    ids = list(
        session.scalars(
            select(Journal.id)
            .join(JournalVersion, current_revision_join())
            .where(
                Journal.company_id == access.company_id,
                Journal.posted_at.is_(None),
                Journal.reverses_id.is_not(None),
                JournalVersion.document_date.between(start, cutoff),
                ~select(effective.id)
                .where(
                    effective.company_id == Journal.company_id,
                    effective.reverses_id == Journal.reverses_id,
                    effective.posted_at.is_not(None),
                )
                .exists(),
            )
            .order_by(Journal.id)
        )
    )
    return Check(
        "pending_corrections",
        "attention" if ids else "no_activity",
        len(ids),
        evidence_ids=tuple(map(str, ids)),
    )


def _visible(check: Callable[[], Check], name: Control) -> Check:
    try:
        return check()
    except PermissionDeniedError:
        return Check(name, "incomplete", coverage_limits=("permission_scope",))


def readiness(session: Session, access: CompanyAccess, year: int) -> Readiness:
    fiscal_carryforward.require_access(access)
    access.require("reconciliation", "view")
    access.require("reports", "view")
    period = fiscal_carryforward.period_for_year(session, access.company_id, year)
    day = period.end_date
    inventory_result = _visible(
        lambda: _financial_check(
            "inventory",
            inventory.inventory_reconciliation(
                session,
                access,
                through_date=day,
                limit=1,
            ),
        ),
        "inventory",
    )
    receivable = _visible(
        lambda: _financial_check(
            "receivables",
            counterparties.counterparty_reconciliation(
                session,
                access,
                direction="receipt",
                through_date=day,
                limit=1,
            ),
        ),
        "receivables",
    )
    payable = _visible(
        lambda: _financial_check(
            "payables",
            counterparties.counterparty_reconciliation(
                session,
                access,
                direction="payment",
                through_date=day,
                limit=1,
            ),
        ),
        "payables",
    )
    bank, cash = _cash_checks(session, access, day)

    interim: list[Check] = []
    for module, name, side, expected in (
        (
            "purchasing",
            "goods_received_not_invoiced",
            "credit",
            fiscal_interim_controls.received_not_invoiced,
        ),
        ("sales", "unbilled_sales", "debit", fiscal_interim_controls.unbilled_sales),
    ):
        if access.can(module, "view"):
            interim.append(
                _balance_check(session, access, day, name, side, expected(session, access, day))
            )
        else:
            interim.append(Check(name, "incomplete", coverage_limits=("permission_scope",)))
    if access.can("treasury", "view"):
        in_transit, transfers = fiscal_interim_controls.cash_in_transit(session, access, day)
        interim.append(
            _balance_check(
                session,
                access,
                day,
                "cash_in_transit",
                "debit",
                in_transit,
                open_items=transfers,
            )
        )
    else:
        interim.append(
            Check("cash_in_transit", "incomplete", coverage_limits=("permission_scope",))
        )

    checks = _check_balances(session, access, day)
    salary = _balance_check(
        session,
        access,
        day,
        "payroll",
        "credit",
        fiscal_interim_controls.payroll_payable(session, access, day),
        role="payroll_payable",
    )
    salary = replace(salary, coverage_limits=(*salary.coverage_limits, "statutory_remittances"))
    return Readiness(
        year,
        day,
        period.version,
        period.is_closed,
        (
            inventory_result,
            receivable,
            payable,
            bank,
            cash,
            _visible(lambda: _asset_check(session, access, day), "fixed_assets"),
            *interim,
            _corrections(session, access, period.start_date, day),
            *checks,
            salary,
            _visible(lambda: _tax_check(session, access, day), "tax"),
        ),
    )


def _check_balances(session: Session, access: CompanyAccess, day: date) -> tuple[Check, ...]:
    if not (access.can("treasury", "view") and access.can("settlements", "view")):
        return (Check("checks", "incomplete", coverage_limits=("permission_scope",)),)
    states = fiscal_interim_controls.outstanding_checks(session, access, day)
    result = []
    for control, side in (
        ("notes_receivable", "debit"),
        ("notes_in_collection", "debit"),
        ("notes_payable", "credit"),
    ):
        expected, count = states.get(control, (Decimal(0), 0))
        result.append(
            _balance_check(session, access, day, control, side, expected, open_items=count)
        )
    return tuple(result)


def evidence_key(year: int, check: Check) -> str:
    return digest((year, asdict(check)))


def assessment(session: Session, access: CompanyAccess, year: int) -> dict:
    report = readiness(session, access, year)
    checks = {evidence_key(year, row): row for row in report.controls}
    differences = {key for key, row in checks.items() if row.status == "differences"}
    attached = fiscal_close_cases.assigned_differences(
        session,
        access,
        year,
        {(checks[key].control, key) for key in differences},
    )
    needs_owner = differences - attached.keys()
    if needs_owner:
        raise ConflictError(
            "assign open cases to the differences found by the year-end checks",
            field_name="reconciliation",
        )
    return {
        "through_date": report.through_date.isoformat(),
        "controls": [
            {
                **asdict(row),
                "evidence_key": key,
                "case_id": str(attached[key][0].id) if key in attached else None,
                "case_version": attached[key][1].version if key in attached else None,
                "owner_membership_id": str(attached[key][1].owner_membership_id)
                if key in attached
                else None,
            }
            for key, row in checks.items()
        ],
    }
