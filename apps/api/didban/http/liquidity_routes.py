"""Company cash verification, operating floor, and daily liquidity API."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.http.treasury_routes import ISODate
from didban.treasury import forecast, forecast_history, liquidity

router = APIRouter(prefix="/api/companies/{company_id}/liquidity", tags=["daily liquidity"])
Rial = Annotated[str, Field(strict=True, pattern=r"^[0-9]{1,26}$")]
SignedRial = Annotated[str, Field(strict=True, pattern=r"^-?[0-9]{1,26}$")]
Version = Annotated[int, Field(strict=True, ge=0)]


class FloorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version
    floor_irr: Rial | None


class VerifyBalanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    balance_date: ISODate
    version: Version
    balance_irr: SignedRial
    restricted_irr: Rial
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class DateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: forecast.DriverKind
    source_id: uuid.UUID
    position: Annotated[int, Field(strict=True, ge=1)] | None = None
    expected_date: ISODate


class ScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    changes: list[DateChange] = Field(min_length=1, max_length=100)


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: ISODate
    scenarios: list[ScenarioRequest] = Field(min_length=1, max_length=10)


class SaveForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: ISODate


@router.get("/balances", response_model=liquidity.CashPosition)
def get_balances(company_id: uuid.UUID, as_of: Annotated[ISODate, Query()], actor: CurrentActor):
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return liquidity.cash_position(session, access, as_of=as_of)


@router.post(
    "/balances/{instrument_id}/verify", response_model=liquidity.Verification, status_code=201
)
def verify_balance(
    company_id: uuid.UUID, instrument_id: uuid.UUID, body: VerifyBalanceRequest, actor: CurrentActor
):
    with company_scope(actor, company_id) as (session, access):
        return liquidity.verify_balance(
            session,
            access,
            instrument_id=instrument_id,
            values=liquidity.VerificationInput(**body.model_dump()),
        )


@router.get("/operating-floor", response_model=liquidity.Floor)
def get_floor(company_id: uuid.UUID, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return liquidity.get_floor(session, access)


@router.put("/operating-floor", response_model=liquidity.Floor)
def set_floor(company_id: uuid.UUID, body: FloorRequest, actor: CurrentActor):
    with company_scope(actor, company_id) as (session, access):
        return liquidity.set_floor(session, access, version=body.version, floor_irr=body.floor_irr)


@router.get("/forecast", response_model=forecast.CashForecast)
def get_forecast(company_id: uuid.UUID, as_of: Annotated[ISODate, Query()], actor: CurrentActor):
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return forecast.forecast(session, access, as_of=as_of)


@router.post("/forecast/compare", response_model=forecast.CashForecast)
def compare_forecasts(company_id: uuid.UUID, body: CompareRequest, actor: CurrentActor):
    scenarios = tuple(
        forecast.Scenario(
            item.name, tuple(forecast.Change(**change.model_dump()) for change in item.changes)
        )
        for item in body.scenarios
    )
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return forecast.forecast(session, access, as_of=body.as_of, scenarios=scenarios)


@router.post("/forecast/snapshots", response_model=forecast_history.SavedForecast, status_code=201)
def save_forecast(
    company_id: uuid.UUID, body: SaveForecastRequest, actor: CurrentActor,
    request_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=120)],
) -> forecast_history.SavedForecast:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return forecast_history.save(session, access, as_of=body.as_of, request_key=request_key)


@router.get(
    "/forecast/snapshots/{snapshot_id}/actuals", response_model=forecast_history.Comparison,
)
def compare_to_actuals(
    company_id: uuid.UUID, snapshot_id: uuid.UUID, through: Annotated[ISODate, Query()],
    actor: CurrentActor,
) -> forecast_history.Comparison:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        return forecast_history.compare(session, access, snapshot_id, through=through)
