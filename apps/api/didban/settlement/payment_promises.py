"""Versioned evidence of customer payment commitments."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError
from didban.ledger.journal_inputs import digest, money, required_text
from didban.persistence.sales_invoice_models import CustomerPaymentPromise
from didban.settlement import service
from didban.trade.orders import lock_current_membership
from didban.treasury.liquidity import TEHRAN

_Row = CustomerPaymentPromise


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[int, Field(strict=True, ge=0)]
    promised_on: date | None
    promised_amount: Annotated[
        str, Field(strict=True, pattern=r"^(?:0|[1-9][0-9]{0,37})(?:\.[0-9]{1,10})?$")
    ] | None
    evidence: str = Field(max_length=500)

    @model_validator(mode="after")
    def complete_terms(self) -> Revision:
        if (self.promised_on is None) != (self.promised_amount is None):
            raise ValueError("provide a date and amount together or withdraw the promise")
        return self


@dataclass(frozen=True)
class Promise:
    invoice_id: uuid.UUID
    version: int
    promised_on: date | None
    currency_code: str
    promised_amount: str | None
    open_at_capture_amount: str | None
    recorded_at: datetime
    recorded_by: uuid.UUID
    evidence: str


def _view(row: _Row) -> Promise:
    return Promise(
        row.invoice_id, row.version, row.promised_on, row.currency_code,
        money(row.promised_amount) if row.promised_amount is not None else None,
        money(row.open_at_capture_amount) if row.open_at_capture_amount is not None else None,
        row.recorded_at, row.recorded_by, row.evidence,
    )


def _query(access: CompanyAccess) -> Select[tuple[_Row]]:
    return select(_Row).where(_Row.company_id == access.company_id)


def history(
    session: Session, access: CompanyAccess, invoice_id: uuid.UUID, *, offset: int, limit: int,
) -> tuple[Promise, ...]:
    today = datetime.now(TEHRAN).date()
    service.invoice_balance(session, access, "receipt", invoice_id, as_of=today)
    rows = session.scalars(
        _query(access).where(_Row.invoice_id == invoice_id)
        .order_by(_Row.version.desc()).offset(offset).limit(limit)
    )
    return tuple(map(_view, rows))


def current_for_open_items(
    session: Session, access: CompanyAccess, items: list[service.OpenItem], as_of: date,
) -> dict[uuid.UUID, _Row]:
    """Return one event per already-authorized open invoice at the review cutoff."""
    if not items:
        return {}
    before = datetime.combine(as_of + timedelta(days=1), time.min, tzinfo=TEHRAN)
    query = (
        _query(access)
        .where(_Row.invoice_id.in_([item.invoice_id for item in items]), _Row.recorded_at < before)
        .distinct(_Row.invoice_id)
        .order_by(_Row.invoice_id, _Row.version.desc())
    )
    return {row.invoice_id: row for row in session.scalars(query)}


def _validate_terms(
    revision: Revision,
    previous: _Row | None,
    currency_code: str,
    open_amount: Decimal | None,
    today: date,
) -> Decimal | None:
    if revision.promised_amount is None:
        if previous is None or previous.promised_amount is None:
            raise ConflictError("there is no recorded promise to withdraw")
        return None
    amount = Decimal(revision.promised_amount)
    if amount <= 0 or (currency_code == "IRR" and amount != amount.to_integral_value()):
        raise InvalidInputError(
            "provide a positive amount in the invoice currency", field_name="promised_amount"
        )
    if open_amount is None:
        raise ConflictError("the open amount in the invoice currency is unavailable")
    if amount > open_amount:
        raise ConflictError(
            "promised amount exceeds the current balance", field_name="promised_amount"
        )
    if revision.promised_on is None or revision.promised_on < today:
        raise InvalidInputError(
            "provide a current or future payment date", field_name="promised_on"
        )
    return amount


def revise(
    session: Session,
    access: CompanyAccess,
    invoice_id: uuid.UUID,
    request_key: str,
    revision: Revision,
) -> Promise:
    access = lock_current_membership(session, access)
    access.require("payment_promises", "edit")
    today = datetime.now(TEHRAN).date()
    balance = service.invoice_balance(
        session, access, "receipt", invoice_id, as_of=today, lock=True
    )
    key = required_text(request_key, "idempotency_key", maximum=120)
    evidence = required_text(revision.evidence, "evidence", maximum=500)
    terms = revision.model_dump(mode="json", exclude={"evidence"})
    if revision.promised_amount is not None:
        terms["promised_amount"] = money(Decimal(revision.promised_amount))
    token = digest((access.actor.user_id, terms, evidence))
    query = _query(access).where(_Row.invoice_id == invoice_id)
    replay = session.scalar(query.where(_Row.request_key == key))
    if replay is not None:
        if replay.request_digest != token:
            raise ConflictError("request key is already in use", field_name="idempotency_key")
        return _view(replay)
    latest = session.scalar(query.order_by(_Row.version.desc()).limit(1))
    if revision.expected_version != (latest.version if latest else 0):
        raise ConflictError("payment promise changed", field_name="expected_version")
    currency = balance.currency_code or "IRR"
    open_text = balance.open_irr if currency == "IRR" else balance.open_original_amount
    open_amount = Decimal(open_text) if open_text is not None else None
    amount = _validate_terms(revision, latest, currency, open_amount, today)
    row = _Row(
        company_id=access.company_id,
        invoice_id=invoice_id,
        version=revision.expected_version + 1,
        request_key=key,
        request_digest=token,
        promised_on=revision.promised_on,
        currency_code=currency,
        promised_amount=amount,
        open_at_capture_amount=open_amount,
        evidence=evidence,
        recorded_by=access.actor.user_id,
    )
    session.add(row)
    record_audit(
        session, access, event="customer_payment_promise.revised",
        detail={"invoice_id": str(invoice_id), "version": row.version, "withdrawn": amount is None},
    )
    session.flush()
    return _view(row)
