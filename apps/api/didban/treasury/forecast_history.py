"""Compare saved cash projections with verified usable cash on the same instruments."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess, record_audit
from didban.errors import ConflictError, InvalidInputError, NotFoundError
from didban.ledger.journal_inputs import money, required_text
from didban.persistence.liquidity_models import CashForecastSnapshot
from didban.treasury import forecast, liquidity


@dataclass(frozen=True)
class SavedForecast:
    id: uuid.UUID
    as_of: date
    created_at: datetime
    profile: str
    policy_version: int
    opening_irr: str | None
    projected_closing_irr: str | None
    coverage_limits: tuple[str, ...]


@dataclass(frozen=True)
class ComparisonDay:
    day: date
    projected_closing_irr: str | None
    forecast_known_net_irr: str
    actual_closing_irr: str | None
    actual_change_irr: str | None
    closing_variance_irr: str | None
    actual_limits: tuple[str, ...]


@dataclass(frozen=True)
class Comparison:
    forecast: SavedForecast
    through: date
    days: tuple[ComparisonDay, ...]


def _today() -> date:
    return datetime.now(ZoneInfo("Asia/Tehran")).date()


def _branch_scope(access: CompanyAccess) -> list[str] | None:
    return (
        None
        if access.branch_scope == "all"
        else sorted(str(branch) for branch in access.branch_ids)
    )


def _require_view(access: CompanyAccess) -> None:
    for module in ("treasury", "reports", "reconciliation", "bank_accounts", "cashboxes"):
        access.require(module, "view")


def _visible(access: CompanyAccess, item: CashForecastSnapshot) -> bool:
    return item.snapshot["branch_scope"] == _branch_scope(access) and (
        not item.snapshot["payroll_included"] or access.can("payroll", "view")
    )


def _view(item: CashForecastSnapshot) -> SavedForecast:
    basis = item.snapshot
    return SavedForecast(
        item.id,
        item.as_of,
        item.created_at,
        basis["profile"],
        basis["policy_version"],
        basis["opening_irr"],
        basis["projected_closing_irr"],
        tuple(basis["coverage_limits"]),
    )


def save(
    session: Session,
    access: CompanyAccess,
    *,
    as_of: date,
    request_key: str,
) -> SavedForecast:
    _require_view(access)
    access.require("cash_forecasts", "create")
    if as_of > _today():
        raise InvalidInputError("forecast cutoff cannot be in the future", field_name="as_of")
    key = required_text(request_key, "idempotency_key", maximum=120)
    item = session.scalar(
        select(CashForecastSnapshot).where(
            CashForecastSnapshot.company_id == access.company_id,
            CashForecastSnapshot.created_by == access.actor.user_id,
            CashForecastSnapshot.request_key == key,
        )
    )
    if item is not None:
        if item.as_of != as_of or not _visible(access, item):
            raise ConflictError("forecast request identity is in use", field_name="idempotency_key")
        return _view(item)
    result = forecast.forecast(session, access, as_of=as_of)
    item = CashForecastSnapshot(
        id=uuid.uuid4(),
        company_id=access.company_id,
        as_of=as_of,
        request_key=key,
        created_by=access.actor.user_id,
        snapshot={
            "profile": result.profile,
            "policy_version": result.policy_version,
            "branch_scope": _branch_scope(access),
            "payroll_included": access.can("payroll", "view"),
            "instrument_ids": [str(account.instrument_id) for account in result.opening.accounts],
            "opening_irr": result.opening.usable_irr,
            "projected_closing_irr": result.baseline.closing_irr,
            "coverage_limits": sorted(
                set(result.baseline.coverage_limits + result.unavailable_sources)
            ),
            "floor_version": result.floor.version,
            "days": [
                {
                    "day": row.day.isoformat(),
                    "closing_irr": row.closing_irr,
                    "inflow_irr": row.known_inflow_irr,
                    "outflow_irr": row.known_outflow_irr,
                }
                for row in result.baseline.days
            ],
        },
    )
    try:
        with session.begin_nested():
            session.add(item)
            session.flush()
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) not in {"23505", "40001"}:
            raise
        raise ConflictError(
            "forecast request is being saved", field_name="idempotency_key"
        ) from exc
    record_audit(
        session, access, event="treasury.forecast_saved", detail={"forecast_id": str(item.id)}
    )
    return _view(item)


def _actual(
    session: Session,
    access: CompanyAccess,
    instrument_ids: set[uuid.UUID],
    day: date,
) -> tuple[str | None, tuple[str, ...]]:
    result = liquidity.cash_position(session, access, as_of=day, instrument_ids=instrument_ids)
    if instrument_ids != {entry.instrument_id for entry in result.accounts}:
        return None, (*result.coverage_limits, "instrument_scope_changed")
    return result.usable_irr, result.coverage_limits


def _delta(left: str | None, right: str | None) -> str | None:
    return money(int(left) - int(right)) if left is not None and right is not None else None


def compare(
    session: Session,
    access: CompanyAccess,
    snapshot_id: uuid.UUID,
    *,
    through: date,
) -> Comparison:
    _require_view(access)
    item = session.scalar(
        select(CashForecastSnapshot).where(
            CashForecastSnapshot.company_id == access.company_id,
            CashForecastSnapshot.id == snapshot_id,
        )
    )
    if item is None or not _visible(access, item):
        raise NotFoundError("saved cash forecast not found")
    days = item.snapshot["days"]
    last = item.as_of + timedelta(days=len(days))
    if not item.as_of < through <= min(last, _today()):
        raise InvalidInputError("select an elapsed day in the saved forecast", field_name="through")
    ids = {uuid.UUID(value) for value in item.snapshot["instrument_ids"]}
    previous, _ = _actual(session, access, ids, item.as_of)
    compared = []
    for row in days[: (through - item.as_of).days]:
        day = date.fromisoformat(row["day"])
        observed, limits = _actual(session, access, ids, day)
        compared.append(
            ComparisonDay(
                day,
                row["closing_irr"],
                money(int(row["inflow_irr"]) - int(row["outflow_irr"])),
                observed,
                _delta(observed, previous),
                _delta(observed, row["closing_irr"]),
                limits,
            )
        )
        previous = observed
    return Comparison(_view(item), through, tuple(compared))
