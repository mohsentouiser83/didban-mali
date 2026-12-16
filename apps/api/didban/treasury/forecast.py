"""Daily cash projections over approved opening cash and dated obligations."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Final, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import InvalidInputError
from didban.ledger.journal_inputs import money
from didban.persistence.models import Company
from didban.settlement import service as settlements
from didban.treasury import forecast_sources, liquidity

DAYS: Final = 30
DriverKind = Literal[
    "customer_invoice",
    "supplier_invoice",
    "incoming_check",
    "outgoing_check",
    "loan_installment",
    "wages_due",
    "purchase_commitment",
    "channel_receipt",
    "transfer_in_transit",
]
FlowDirection = Literal["inflow", "outflow"]
TimingBasis = Literal["customer_history", "due_date", "scenario"]
UnknownTiming = Literal[
    "missing_due_date",
    "insufficient_receipt_history",
    "expected_date_elapsed",
    "foreign_currency_cash_amount_unavailable",
    "purchase_payment_schedule_unavailable",
    "channel_payout_schedule_unavailable",
    "transfer_arrival_date_unavailable",
]


@dataclass(frozen=True)
class Driver:
    kind: DriverKind
    source_id: uuid.UUID
    position: int | None
    reference: str
    direction: FlowDirection
    amount_irr: str | None
    due_date: date | None
    expected_date: date | None
    timing: TimingBasis | None
    missing: UnknownTiming | None
    receipt_count: int | None = None
    lag_days: int | None = None
    expected_delivery_date: date | None = None


@dataclass(frozen=True)
class Change:
    kind: DriverKind
    source_id: uuid.UUID
    position: int | None
    expected_date: date


@dataclass(frozen=True)
class Scenario:
    name: str
    changes: tuple[Change, ...]


@dataclass(frozen=True)
class DatedAmount:
    day: date
    amount_irr: str


@dataclass(frozen=True)
class ForecastDay:
    day: date
    known_inflow_irr: str
    known_outflow_irr: str
    closing_irr: str | None
    operating_floor_shortfall_irr: str | None
    negative_cash_shortfall_irr: str | None
    drivers: tuple[Driver, ...]


@dataclass(frozen=True)
class Projection:
    days: tuple[ForecastDay, ...]
    unknown_drivers: tuple[Driver, ...]
    coverage_limits: tuple[str, ...]
    first_floor_shortfall: DatedAmount | None
    first_negative_cash: DatedAmount | None
    lowest_balance: DatedAmount | None
    closing_irr: str | None


@dataclass(frozen=True)
class ScenarioResult:
    name: str
    changes: tuple[Change, ...]
    projection: Projection
    closing_change_irr: str | None
    lowest_balance_change_irr: str | None


@dataclass(frozen=True)
class CashForecast:
    as_of: date
    profile: str
    opening: liquidity.CashPosition
    floor: liquidity.Floor
    baseline: Projection
    scenarios: tuple[ScenarioResult, ...]
    unavailable_sources: tuple[str, ...]
    horizon_days: int = DAYS
    policy_version: int = 2


def _due_driver(
    kind: DriverKind,
    source_id: uuid.UUID,
    position: int | None,
    reference: str,
    direction: FlowDirection,
    amount: str,
    due: date | None,
    as_of: date,
) -> Driver:
    missing: UnknownTiming | None = None
    if due is None:
        missing = "missing_due_date"
    elif due <= as_of:
        missing = "expected_date_elapsed"
    return Driver(
        kind,
        source_id,
        position,
        reference,
        direction,
        amount,
        due,
        due if missing is None else None,
        "due_date" if missing is None else None,
        missing,
    )


def _invoice_driver(
    item: settlements.OpenItem,
    direction: FlowDirection,
    as_of: date,
    lag: forecast_sources.ReceiptLag | None,
) -> Driver:
    kind = "customer_invoice" if direction == "inflow" else "supplier_invoice"
    driver = _due_driver(
        kind,
        item.invoice_id,
        None,
        item.invoice_reference,
        direction,
        item.open_irr,
        item.due_date,
        as_of,
    )
    if item.currency_code not in (None, "IRR"):
        return replace(
            driver,
            amount_irr=None,
            expected_date=None,
            timing=None,
            missing="foreign_currency_cash_amount_unavailable",
        )
    if direction == "outflow" or item.due_date is None:
        return driver
    if lag is None:
        return replace(
            driver, expected_date=None, timing=None, missing="insufficient_receipt_history"
        )
    try:
        expected = item.due_date + timedelta(days=lag.days)
    except OverflowError as exc:
        raise InvalidInputError(
            "the estimated date is outside the supported range", field_name="as_of"
        ) from exc
    return replace(
        driver,
        expected_date=expected if expected > as_of else None,
        timing="customer_history",
        missing=None if expected > as_of else "expected_date_elapsed",
        lag_days=lag.days,
        receipt_count=lag.receipt_count,
    )


def customer_receipt_drivers(
    session: Session, access: CompanyAccess, as_of: date, receipts: list[settlements.OpenItem],
) -> list[Driver]:
    lags = forecast_sources.customer_lags(
        session,
        access,
        as_of,
        forecast_sources.effective_journals(access, as_of),
        {item.counterparty_id for item in receipts},
    )
    return [
        _invoice_driver(item, "inflow", as_of, lags.get(item.counterparty_id)) for item in receipts
    ]


def _drivers(session: Session, access: CompanyAccess, as_of: date) -> list[Driver]:
    receipts = settlements.open_items(session, access, direction="receipt", as_of=as_of)
    payments = settlements.open_items(session, access, direction="payment", as_of=as_of)
    posted = forecast_sources.effective_journals(access, as_of)
    result = customer_receipt_drivers(session, access, as_of, receipts)
    result.extend(_invoice_driver(item, "outflow", as_of, None) for item in payments)
    for check in forecast_sources.uncleared_checks(session, access, posted):
        incoming = check.direction == "receipt"
        result.append(
            _due_driver(
                "incoming_check" if incoming else "outgoing_check",
                check.id,
                None,
                check.reference,
                "inflow" if incoming else "outflow",
                money(check.amount_irr),
                check.due_date,
                as_of,
            )
        )
    result.extend(
        _due_driver(
            "loan_installment",
            row.loan_id,
            row.position,
            row.reference,
            "outflow",
            money(row.remaining_irr),
            row.due_date,
            as_of,
        )
        for row in forecast_sources.loan_payments(session, access, posted)
    )
    result.extend(
        _due_driver(
            "wages_due",
            row.slip_id,
            None,
            "حقوق پرداختنی",
            "outflow",
            money(row.remaining_irr),
            row.due_date,
            as_of,
        )
        for row in forecast_sources.wage_payments(session, access, posted)
    )
    result.extend(
        Driver(
            "purchase_commitment",
            order_id,
            None,
            supplier,
            "outflow",
            None,
            None,
            None,
            None,
            "purchase_payment_schedule_unavailable",
            expected_delivery_date=delivery,
        )
        for order_id, supplier, delivery in forecast_sources.unbilled_purchase_orders(
            session, access, as_of, posted
        )
    )
    result.extend(
        Driver(
            "channel_receipt",
            receipt_id,
            None,
            reference,
            "inflow",
            None,
            None,
            None,
            None,
            "channel_payout_schedule_unavailable",
        )
        for receipt_id, reference in forecast_sources.unsettled_channel_receipts(
            session, access, as_of, posted
        )
    )
    result.extend(
        Driver(
            "transfer_in_transit",
            row.id,
            None,
            row.reference,
            "inflow",
            money(row.amount_irr),
            None,
            None,
            None,
            "transfer_arrival_date_unavailable",
        )
        for row in forecast_sources.cash_in_transit(session, access, posted)
    )
    return result


def _project(
    as_of: date,
    opening: liquidity.CashPosition,
    floor: liquidity.Floor,
    drivers: list[Driver],
    profile: str,
) -> Projection:
    limits = set(opening.coverage_limits)
    if profile == "manufacturing":
        limits.add("manufacturing_cash_drivers_unavailable")
    unknown = tuple(driver for driver in drivers if driver.missing is not None)
    if unknown:
        limits.add("unresolved_cash_drivers")
    daily: defaultdict[date, list[Driver]] = defaultdict(list)
    for driver in drivers:
        if driver.expected_date is not None:
            daily[driver.expected_date].append(driver)
    balance = int(opening.usable_irr) if opening.usable_irr is not None and not limits else None
    floor_amount = int(floor.floor_irr) if floor.floor_irr is not None else None

    days: list[ForecastDay] = []
    floor_first = negative_first = lowest = None
    minimum = None
    for offset in range(1, DAYS + 1):
        day = as_of + timedelta(days=offset)
        evidence = tuple(daily.get(day, ()))
        inflow = sum(int(item.amount_irr) for item in evidence if item.direction == "inflow")
        outflow = sum(int(item.amount_irr) for item in evidence if item.direction == "outflow")
        floor_shortfall = negative_shortfall = None
        if balance is not None:
            balance += inflow - outflow
            negative_shortfall = max(-balance, 0)
            if negative_shortfall and negative_first is None:
                negative_first = DatedAmount(day, money(negative_shortfall))
            if floor_amount is not None:
                floor_shortfall = max(floor_amount - balance, 0)
                if floor_shortfall and floor_first is None:
                    floor_first = DatedAmount(day, money(floor_shortfall))
            if minimum is None or balance < minimum:
                minimum, lowest = balance, DatedAmount(day, money(balance))
        days.append(
            ForecastDay(
                day,
                money(inflow),
                money(outflow),
                money(balance) if balance is not None else None,
                money(floor_shortfall) if floor_shortfall is not None else None,
                money(negative_shortfall) if negative_shortfall is not None else None,
                evidence,
            )
        )
    return Projection(
        tuple(days),
        unknown,
        tuple(sorted(limits)),
        floor_first,
        negative_first,
        lowest,
        money(balance) if balance is not None else None,
    )


def _apply_changes(drivers: list[Driver], scenario: Scenario, as_of: date) -> list[Driver]:
    latest = {(driver.kind, driver.source_id, driver.position): driver for driver in drivers}
    seen = set()
    for change in scenario.changes:
        key = (change.kind, change.source_id, change.position)
        driver = latest.get(key)
        if (
            key in seen
            or driver is None
            or driver.amount_irr is None
            or change.expected_date <= as_of
        ):
            raise InvalidInputError(
                "select a known cash driver once and provide a date after the cutoff",
                field_name="scenarios",
            )
        seen.add(key)
        latest[key] = replace(
            driver, expected_date=change.expected_date, timing="scenario", missing=None
        )
    return list(latest.values())


def _delta(new: str | None, previous: str | None) -> str | None:
    return money(int(new) - int(previous)) if new is not None and previous is not None else None


def validate_cutoff(as_of: date) -> None:
    earliest = date.min + timedelta(days=180)
    latest = min(datetime.now(liquidity.TEHRAN).date(), date.max - timedelta(days=DAYS))
    if not earliest <= as_of <= latest:
        raise InvalidInputError("provide a current or past forecast cutoff", field_name="as_of")


def forecast(
    session: Session, access: CompanyAccess, *, as_of: date, scenarios: tuple[Scenario, ...] = ()
) -> CashForecast:
    validate_cutoff(as_of)
    opening = liquidity.cash_position(session, access, as_of=as_of)
    floor = liquidity.get_floor(session, access)
    profile = session.scalar(select(Company.profile).where(Company.id == access.company_id))
    drivers = _drivers(session, access, as_of)
    baseline = _project(as_of, opening, floor, drivers, profile)
    alternatives = []
    for scenario in scenarios:
        result = _project(as_of, opening, floor, _apply_changes(drivers, scenario, as_of), profile)
        alternatives.append(
            ScenarioResult(
                scenario.name,
                scenario.changes,
                result,
                _delta(result.closing_irr, baseline.closing_irr),
                _delta(
                    result.lowest_balance.amount_irr if result.lowest_balance else None,
                    baseline.lowest_balance.amount_irr if baseline.lowest_balance else None,
                ),
            )
        )
    unavailable = ("payroll_tax_and_insurance_remittances",)
    if profile == "manufacturing":
        unavailable += ("production_cash_schedule",)
    return CashForecast(as_of, profile, opening, floor, baseline, tuple(alternatives), unavailable)
