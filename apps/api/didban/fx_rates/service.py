"""Effective-dated foreign-currency rates and D20 confirmations."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.company import currencies
from didban.errors import InvalidInputError, NotFoundError
from didban.persistence.currency_rate_models import CurrencyRate, CurrencyRateConfirmation

MAX_SOURCE: Final = 120
MAX_EVIDENCE: Final = 500
MAX_REASON: Final = 500
RATE_SCALE: Final = 10


@dataclass(frozen=True)
class RateInput:
    effective_date: date
    rate_irr: Decimal
    source: str
    source_evidence: str
    reason: str | None


@dataclass(frozen=True)
class RateRecord:
    currency_code: str
    effective_date: date
    version: int
    rate_irr: str
    source: str
    source_evidence: str
    is_manual: bool
    reason: str | None
    created_by: uuid.UUID
    created_at: datetime


@dataclass(frozen=True)
class RateProposal:
    currency_code: str
    target_date: date
    proposed_effective_date: date | None
    proposed_version: int | None
    proposed_rate_irr: str | None
    proposed_source: str | None
    needs_confirmation: bool


def _text(value: str, field: str, maximum: int) -> str:
    value = value.strip()
    if not value or len(value) > maximum or "\x00" in value:
        raise InvalidInputError(f"{field} must be 1 to {maximum} characters", field_name=field)
    return value


def _rate(value: Decimal) -> Decimal:
    if not isinstance(value, Decimal) or value <= 0 or value.as_tuple().exponent < -RATE_SCALE:
        raise InvalidInputError(
            "rate must be positive with at most 10 decimals", field_name="rate_irr"
        )
    return value


def _currency(session: Session, access: CompanyAccess, code: str):
    normalized = currencies.currency_code(code, field_name="currency_code")
    if normalized == "IRR":
        raise InvalidInputError(
            "the functional currency has no exchange rate", field_name="currency_code"
        )
    config = session.get(
        __import__(
            "didban.persistence.master_data_models", fromlist=["CompanyCurrency"]
        ).CompanyCurrency,
        (access.company_id, normalized),
    )
    if config is None:
        raise InvalidInputError("currency is not configured", field_name="currency_code")
    return normalized, config


def _record(row: CurrencyRate) -> RateRecord:
    return RateRecord(
        currency_code=row.currency_code,
        effective_date=row.effective_date,
        version=row.version,
        rate_irr=format(row.rate_irr, "f"),
        source=row.source,
        source_evidence=row.source_evidence,
        is_manual=row.is_manual,
        reason=row.reason,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def require_stored_rate(
    session: Session,
    company_id: uuid.UUID,
    currency_code: str,
    effective_date: date | None,
    version: int | None,
    *,
    rate_irr: Decimal | None,
    source: str | None,
    target_date: date,
    field_name: str,
) -> CurrencyRate:
    rate = session.get(CurrencyRate, (company_id, currency_code, effective_date, version))
    if (
        rate is None
        or rate.effective_date > target_date
        or rate.rate_irr != rate_irr
        or rate.source != source
        or (rate.is_manual and not rate.reason)
    ):
        raise InvalidInputError(
            "select an applicable stored rate with its source and version", field_name=field_name
        )
    return rate


def rate_confirmation(
    session: Session, rate: CurrencyRate, target_date: date, *, field_name: str
) -> CurrencyRateConfirmation | None:
    if rate.effective_date == target_date and not rate.is_manual:
        return None
    confirmation = session.scalar(
        select(CurrencyRateConfirmation)
        .where(
            CurrencyRateConfirmation.company_id == rate.company_id,
            CurrencyRateConfirmation.currency_code == rate.currency_code,
            CurrencyRateConfirmation.target_date == target_date,
            CurrencyRateConfirmation.rate_effective_date == rate.effective_date,
            CurrencyRateConfirmation.rate_version == rate.version,
            CurrencyRateConfirmation.rate_irr == rate.rate_irr,
            CurrencyRateConfirmation.source == rate.source,
        )
        .order_by(CurrencyRateConfirmation.confirmed_at, CurrencyRateConfirmation.id)
        .limit(1)
    )
    if confirmation is None:
        raise InvalidInputError("confirm the exchange rate for this date", field_name=field_name)
    return confirmation


def confirmation_evidence(confirmation: CurrencyRateConfirmation | None) -> dict[str, str]:
    if confirmation is None:
        return {}
    return {
        "rate_confirmation_id": str(confirmation.id),
        "rate_confirmed_by": str(confirmation.confirmed_by),
        "rate_confirmed_at": confirmation.confirmed_at.isoformat(),
    }


def create(
    session: Session, access: CompanyAccess, *, currency_code: str, values: RateInput,
    manual: bool = False,
) -> RateRecord:
    access.require("company_settings", "edit")
    code, config = _currency(session, access, currency_code)
    rate = _rate(values.rate_irr)
    source = _text(values.source, "source", MAX_SOURCE)
    evidence = _text(values.source_evidence, "source_evidence", MAX_EVIDENCE)
    reason = _text(values.reason, "reason", MAX_REASON) if values.reason else None
    is_manual = manual or source != config.default_rate_source
    if is_manual and reason is None:
        raise InvalidInputError("a manual rate requires its reason", field_name="reason")
    key = f"didban.fx.rate:{access.company_id}:{code}:{values.effective_date}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
    version = (
        session.scalar(
            select(func.coalesce(func.max(CurrencyRate.version), 0)).where(
                CurrencyRate.company_id == access.company_id,
                CurrencyRate.currency_code == code,
                CurrencyRate.effective_date == values.effective_date,
            )
        )
        or 0
    )
    row = CurrencyRate(
        company_id=access.company_id,
        currency_code=code,
        effective_date=values.effective_date,
        version=version + 1,
        rate_irr=rate,
        source=source,
        source_evidence=evidence,
        is_manual=is_manual,
        reason=reason,
        created_by=access.actor.user_id,
    )
    session.add(row)
    session.flush()
    record_audit(
        session,
        access,
        event="company_settings.currency_rate_added",
        detail={
            "currency_code": code,
            "effective_date": values.effective_date.isoformat(),
            "version": row.version,
        },
    )
    return _record(row)


def default_rate_on(
    session: Session, access: CompanyAccess, currency_code: str, day: date,
) -> CurrencyRate:
    code, config = _currency(session, access, currency_code)
    key = f"didban.fx.rate:{access.company_id}:{code}:{day}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
    rate = session.scalar(select(CurrencyRate).where(
        CurrencyRate.company_id == access.company_id,
        CurrencyRate.currency_code == code,
        CurrencyRate.effective_date == day,
        CurrencyRate.source == config.default_rate_source,
        CurrencyRate.is_manual.is_(False),
    ).order_by(CurrencyRate.version.desc()).limit(1))
    if rate is None:
        raise InvalidInputError(
            "record the configured exchange rate for this transaction date",
            field_name="document_date",
        )
    return rate


def list_rates(
    session: Session, access: CompanyAccess, *, currency_code: str | None = None,
) -> list[RateRecord]:
    access.require("company_settings", "view")
    query = select(CurrencyRate).where(CurrencyRate.company_id == access.company_id)
    if currency_code is not None:
        code, _ = _currency(session, access, currency_code)
        query = query.where(CurrencyRate.currency_code == code)
    return [_record(row) for row in session.scalars(
        query.order_by(CurrencyRate.effective_date.desc(), CurrencyRate.version.desc(),
                       CurrencyRate.currency_code)
    )]


def _proposed_rate(
    session: Session, company_id: uuid.UUID, code: str, source: str, target_date: date
) -> CurrencyRate | None:
    return session.scalar(
        select(CurrencyRate)
        .where(
            CurrencyRate.company_id == company_id,
            CurrencyRate.currency_code == code,
            CurrencyRate.effective_date <= target_date,
            CurrencyRate.source == source,
            CurrencyRate.is_manual.is_(False),
        )
        .order_by(CurrencyRate.effective_date.desc(), CurrencyRate.version.desc())
        .limit(1)
    )


def proposal(
    session: Session, access: CompanyAccess, *, currency_code: str, target_date: date
) -> RateProposal:
    access.require("company_settings", "view")
    code, config = _currency(session, access, currency_code)
    row = _proposed_rate(session, access.company_id, code, config.default_rate_source, target_date)
    return RateProposal(
        code,
        target_date,
        row.effective_date if row else None,
        row.version if row else None,
        format(row.rate_irr, "f") if row else None,
        row.source if row else None,
        row is not None,
    )


def confirm(
    session: Session,
    access: CompanyAccess,
    *,
    currency_code: str,
    target_date: date,
    rate_effective_date: date | None,
    rate_version: int | None,
    rate_irr: Decimal | None,
    source: str,
    evidence: str,
    reason: str,
) -> RateRecord:
    access.require("company_settings", "edit")
    code, config = _currency(session, access, currency_code)
    evidence = _text(evidence, "evidence", MAX_EVIDENCE)
    reason = _text(reason, "reason", MAX_REASON)
    source = _text(source, "source", MAX_SOURCE)
    manual = rate_irr is not None
    if manual:
        value = _rate(rate_irr)
        rate_effective_date = rate_effective_date or target_date
        if rate_effective_date > target_date:
            raise InvalidInputError(
                "rate date follows the target date", field_name="rate_effective_date"
            )
        created = create(
            session,
            access,
            currency_code=code,
            values=RateInput(rate_effective_date, value, source, evidence, reason),
            manual=True,
        )
        source_row = session.get(
            CurrencyRate, (access.company_id, code, created.effective_date, created.version)
        )
    else:
        if rate_effective_date is None or rate_version is None:
            raise InvalidInputError(
                "a proposed rate version is required", field_name="rate_version"
            )
        source_row = _proposed_rate(
            session, access.company_id, code, config.default_rate_source, target_date
        )
        if (
            source_row is None
            or source_row.source != source
            or source_row.effective_date != rate_effective_date
            or source_row.version != rate_version
        ):
            raise InvalidInputError(
                "the proposed rate is not applicable", field_name="rate_version"
            )
    if source_row is None:
        raise NotFoundError("rate not found")
    session.add(
        CurrencyRateConfirmation(
            id=uuid.uuid4(),
            company_id=access.company_id,
            currency_code=code,
            target_date=target_date,
            rate_effective_date=source_row.effective_date,
            rate_version=source_row.version,
            rate_irr=source_row.rate_irr,
            proposal=not manual,
            source=source_row.source,
            evidence=evidence,
            reason=reason,
            confirmed_by=access.actor.user_id,
        )
    )
    session.flush()
    return _record(source_row)
