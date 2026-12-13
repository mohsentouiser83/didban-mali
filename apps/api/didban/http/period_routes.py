"""Authorized endpoints for fiscal periods and their annual and monthly posting locks."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Path, status
from pydantic import BaseModel, ConfigDict, Field

from didban.company.jalali import MAX_YEAR, MIN_YEAR
from didban.http.access_routes import company_scope
from didban.http.security import CurrentActor
from didban.ledger import periods

YearPath = Annotated[int, Path(ge=MIN_YEAR, le=MAX_YEAR)]
MonthPath = Annotated[int, Path(ge=1, le=12)]
router = APIRouter(prefix="/api/companies/{company_id}/periods", tags=["fiscal periods"])


class PeriodOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fiscal_year: int
    start_date: date
    end_date: date
    is_closed: bool
    version: int


class MonthOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fiscal_year: int
    month: int
    start_date: date
    end_date: date
    is_closed: bool
    version: int


class PeriodsOut(BaseModel):
    current_fiscal_year: int
    periods: list[PeriodOut]


class PeriodCreateRequest(BaseModel):
    fiscal_year: int = Field(strict=True, ge=MIN_YEAR, le=MAX_YEAR)


class PeriodLockRequest(BaseModel):
    version: int = Field(strict=True, ge=1)
    is_closed: bool = Field(strict=True)
    reason: str = Field(min_length=1, max_length=periods.MAX_REASON_LENGTH)


class PeriodEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action: periods.PeriodAction
    version: int
    reason: str | None
    actor_name: str | None
    created_at: datetime


@router.get("", response_model=PeriodsOut)
def list_periods(company_id: uuid.UUID, actor: CurrentActor) -> PeriodsOut:
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    with company_scope(actor, company_id) as (session, access):
        year, rows = periods.list_periods(session, access, today=today)
        return PeriodsOut(
            current_fiscal_year=year,
            periods=[PeriodOut.model_validate(row) for row in rows],
        )


@router.post("", response_model=PeriodOut, status_code=status.HTTP_201_CREATED)
def create_period(
    company_id: uuid.UUID, body: PeriodCreateRequest, actor: CurrentActor
) -> PeriodOut:
    with company_scope(actor, company_id) as (session, access):
        return PeriodOut.model_validate(
            periods.create_period(session, access, year=body.fiscal_year)
        )


@router.put("/{year}/lock", response_model=PeriodOut)
def change_lock(
    company_id: uuid.UUID, year: YearPath, body: PeriodLockRequest, actor: CurrentActor
) -> PeriodOut:
    with company_scope(actor, company_id) as (session, access):
        return PeriodOut.model_validate(
            periods.change_lock(
                session, access, year=year, version=body.version,
                is_closed=body.is_closed, reason=body.reason,
            )
        )


@router.get("/{year}/history", response_model=list[PeriodEventOut])
def history(company_id: uuid.UUID, year: YearPath, actor: CurrentActor) -> list[PeriodEventOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            PeriodEventOut.model_validate(event)
            for event in periods.history(session, access, year=year)
        ]


@router.get("/{year}/months", response_model=list[MonthOut])
def list_months(company_id: uuid.UUID, year: YearPath, actor: CurrentActor) -> list[MonthOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            MonthOut.model_validate(row)
            for row in periods.month_rows(session, access, year=year)
        ]


@router.put("/{year}/months/{month}/lock", response_model=MonthOut)
def change_month_lock(
    company_id: uuid.UUID,
    year: YearPath,
    month: MonthPath,
    body: PeriodLockRequest,
    actor: CurrentActor,
) -> MonthOut:
    with company_scope(actor, company_id) as (session, access):
        return MonthOut.model_validate(
            periods.change_month_lock(
                session, access, year=year, month=month, version=body.version,
                is_closed=body.is_closed, reason=body.reason,
            )
        )


@router.get("/{year}/months/{month}/history", response_model=list[PeriodEventOut])
def month_history(
    company_id: uuid.UUID, year: YearPath, month: MonthPath, actor: CurrentActor
) -> list[PeriodEventOut]:
    with company_scope(actor, company_id) as (session, access):
        return [
            PeriodEventOut.model_validate(event)
            for event in periods.month_history(session, access, year=year, month=month)
        ]
