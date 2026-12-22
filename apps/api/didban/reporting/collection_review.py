"""Prioritize open receivables using recorded promises and approved receipt history."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Literal
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.errors import ConflictError, InvalidInputError
from didban.ledger.journal_inputs import digest, money
from didban.persistence.sales_invoice_models import CustomerPaymentPromise
from didban.reporting import work_queue
from didban.settlement import payment_promises, service
from didban.treasury import forecast

Priority = Literal[
    "verify_elapsed_promise", "overdue", "due_today", "clarify_due_date", "scheduled"
]
_ORDER: tuple[Priority, ...] = (
    "verify_elapsed_promise", "overdue", "due_today", "clarify_due_date", "scheduled",
)


@dataclass(frozen=True)
class PaymentEvidence:
    version: int
    status: Literal["recorded", "withdrawn"]
    promised_on: date | None
    currency_code: str
    promised_amount: str | None
    full_balance_at_capture: bool
    source_path: str


@dataclass(frozen=True)
class Row:
    item: service.OpenItem
    approved_timing: forecast.Driver
    payment_evidence: PaymentEvidence | None
    priority: Priority
    in_horizon_promise_scenario_inflow_irr: str | None
    followup_source: work_queue.Source | None
    credit_review_path: str
    open_items_path: str


@dataclass(frozen=True)
class Review:
    as_of: date
    total_open_irr: str
    total: int
    rows: tuple[Row, ...]
    source_version: str
    export_path: str
    policy_version: int = 1


def _priority(
    item: service.OpenItem, promise: CustomerPaymentPromise | None, as_of: date
) -> Priority:
    if promise is not None and promise.promised_on is not None and promise.promised_on < as_of:
        return "verify_elapsed_promise"
    if item.due_date is None:
        return "clarify_due_date"
    if item.due_date < as_of:
        return "overdue"
    return "due_today" if item.due_date == as_of else "scheduled"


def _promise_evidence(row: CustomerPaymentPromise, path: str) -> PaymentEvidence:
    recorded = row.promised_amount is not None
    return PaymentEvidence(
        row.version, "recorded" if recorded else "withdrawn", row.promised_on,
        row.currency_code,
        money(row.promised_amount) if row.promised_amount is not None else None,
        recorded and row.promised_amount == row.open_at_capture_amount, path,
    )


def _modeled_amount(
    item: service.OpenItem, driver: forecast.Driver, evidence: PaymentEvidence | None, as_of: date,
) -> str | None:
    if (
        evidence is None or evidence.promised_on is None or evidence.promised_amount is None
        or evidence.currency_code != "IRR"
        or not evidence.full_balance_at_capture
        or int(item.open_irr) > int(evidence.promised_amount)
        or not as_of < evidence.promised_on <= as_of + timedelta(days=forecast.DAYS)
    ):
        return None
    return driver.amount_irr


def _row(
    access: CompanyAccess,
    item: service.OpenItem,
    driver: forecast.Driver,
    promise: CustomerPaymentPromise | None,
    as_of: date,
) -> Row:
    prefix = f"/api/companies/{access.company_id}"
    query = urlencode({"counterparty_id": item.counterparty_id, "as_of": as_of})
    balance = f"{prefix}/settlements/receipt/open-items"
    evidence = (
        _promise_evidence(promise, f"{balance}/{item.invoice_id}/payment-promises")
        if promise is not None else None
    )
    followup = (
        work_queue.Source(kind="collection_followup", source_id=item.invoice_id, as_of=as_of)
        if access.can("collection_review", "create") else None
    )
    return Row(
        item, driver, evidence, _priority(item, promise, as_of),
        _modeled_amount(item, driver, evidence, as_of), followup,
        f"{prefix}/stage2/credit-snapshot?{query}", f"{balance}?{query}",
    )


def _sort_key(row: Row) -> tuple[int, date, date, int, str]:
    item, evidence = row.item, row.payment_evidence
    day = (
        evidence.promised_on if row.priority == "verify_elapsed_promise" and evidence
        else item.due_date or row.approved_timing.expected_date
    )
    estimated = row.approved_timing.expected_date
    return (
        _ORDER.index(row.priority), day or date.max, estimated or date.min,
        -int(item.open_irr), str(item.invoice_id),
    )


def read(
    session: Session,
    access: CompanyAccess,
    as_of: date,
    *,
    limit: int | None,
    offset: int = 0,
    source_version: str | None = None,
) -> Review:
    access.require("collection_review", "view")
    forecast.validate_cutoff(as_of)
    items = service.open_items(session, access, direction="receipt", as_of=as_of)
    promises = payment_promises.current_for_open_items(session, access, items, as_of)
    drivers = forecast.customer_receipt_drivers(session, access, as_of, items)
    rows = sorted(
        (
            _row(access, item, driver, promises.get(item.invoice_id), as_of)
            for item, driver in zip(items, drivers, strict=True)
        ),
        key=_sort_key,
    )
    version = digest((access.company_id, as_of, tuple(map(asdict, rows))))
    if source_version is not None and version != source_version:
        raise ConflictError("collection review changed", field_name="source_version")
    query = urlencode({"as_of": as_of, "source_version": version})
    path = f"/api/companies/{access.company_id}/financial-review/collections-priority/export"
    end = offset + limit if limit is not None else None
    return Review(
        as_of, str(sum(int(row.item.open_irr) for row in rows)), len(rows),
        tuple(rows[offset:end]), version, f"{path}?{query}",
    )


def compare_promise(
    session: Session, access: CompanyAccess, as_of: date, invoice_id: uuid.UUID, version: str,
) -> forecast.CashForecast:
    review = read(session, access, as_of, limit=None, source_version=version)
    candidate = next((row for row in review.rows if row.item.invoice_id == invoice_id), None)
    if (
        candidate is None or candidate.in_horizon_promise_scenario_inflow_irr is None
        or candidate.payment_evidence is None or candidate.payment_evidence.promised_on is None
    ):
        raise InvalidInputError(
            "select a current full-balance payment promise in the forecast window"
        )
    change = forecast.Change(
        "customer_invoice", invoice_id, None, candidate.payment_evidence.promised_on
    )
    scenario = forecast.Scenario("وصول در تاریخ قول پرداخت", (change,))
    return forecast.forecast(session, access, as_of=as_of, scenarios=(scenario,))
