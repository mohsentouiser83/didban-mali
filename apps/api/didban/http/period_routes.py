"""Authorized endpoints for fiscal periods and their annual and monthly posting locks."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_serializer
from sqlalchemy.orm import Session

from didban.access.service import CompanyAccess
from didban.company.jalali import MAX_YEAR, MIN_YEAR
from didban.errors import NotFoundError
from didban.http.access_routes import AccessOut, access_out, company_scope
from didban.http.journal_routes import JournalOut, Key, journal_out
from didban.http.security import CurrentActor
from didban.ledger import (
    fiscal_carryforward,
    fiscal_close_cases,
    fiscal_close_controls,
    journal_range_locks,
    journals,
    periods,
)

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


def _periods_out(session: Session, access: CompanyAccess) -> PeriodsOut:
    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    year, rows = periods.list_periods(session, access, today=today)
    return PeriodsOut(
        current_fiscal_year=year,
        periods=[PeriodOut.model_validate(row) for row in rows],
    )


class WorkspaceOut(BaseModel):
    access: AccessOut
    periods: PeriodsOut | None


@router.get("/workspace")
def workspace(company_id: uuid.UUID, actor: CurrentActor) -> WorkspaceOut:
    with company_scope(actor, company_id) as (session, access):
        return WorkspaceOut(
            access=access_out(access),
            periods=_periods_out(session, access) if access.can("periods", "view") else None,
        )


@router.get("", response_model=PeriodsOut)
def list_periods(company_id: uuid.UUID, actor: CurrentActor) -> PeriodsOut:
    with company_scope(actor, company_id) as (session, access):
        return _periods_out(session, access)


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


class FiscalCloseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_key: Key
    reason: str = Field(min_length=1, max_length=periods.MAX_REASON_LENGTH)


class CarryforwardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    closing_journal_id: uuid.UUID
    opening_journal_id: uuid.UUID | None
    source_year: int
    target_year: int
    created_at: datetime


@router.post("/{year}/closing-draft", status_code=status.HTTP_201_CREATED)
def create_closing_draft(
    company_id: uuid.UUID, year: YearPath, body: FiscalCloseRequest, actor: CurrentActor,
) -> JournalOut:
    with company_scope(actor, company_id) as (session, access):
        return journal_out(journals.prepare_fiscal_close(
            session, access, year=year, request_key=body.request_key, reason=body.reason,
        ))


@router.get("/{year}/carryforwards")
def carryforwards(
    company_id: uuid.UUID, year: YearPath, actor: CurrentActor,
) -> list[CarryforwardOut]:
    with company_scope(actor, company_id) as (session, access):
        return [CarryforwardOut.model_validate(row) for row in fiscal_carryforward.history(
            session, access, year,
        )]


class CloseCheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    control: fiscal_close_cases.Control
    status: fiscal_close_controls.State
    open_items: int | None
    ledger_irr: str | None
    subledger_irr: str | None
    difference_irr: str | None
    coverage_limits: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    evidence_key: str | None = None
    case_id: uuid.UUID | None = None
    case_version: int | None = None
    owner_membership_id: uuid.UUID | None = None


class ReadinessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    fiscal_year: int
    through_date: date
    period_version: int
    period_locked: bool
    controls: tuple[CloseCheckOut, ...]


class CloseCaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    control: fiscal_close_cases.Control
    owner_membership_id: uuid.UUID
    evidence_key: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=500)


class ReviewCloseCaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    owner_membership_id: uuid.UUID
    status: fiscal_close_cases.Status
    note: str = Field(min_length=1, max_length=500)


class CaseEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    owner_membership_id: uuid.UUID
    status: fiscal_close_cases.Status
    note: str
    actor_id: uuid.UUID
    created_at: datetime


class CloseCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fiscal_year: int
    control: fiscal_close_cases.Control
    evidence_key: str
    description: str
    created_by: uuid.UUID
    created_at: datetime
    current: CaseEventOut | None = None

    @classmethod
    def from_record(cls, record: fiscal_close_cases.CaseRecord) -> CloseCaseOut:
        row, event = record
        return cls.model_validate(row).model_copy(update={
            "current": CaseEventOut.model_validate(event),
        })


@router.get("/{year}/close-readiness")
def close_readiness(company_id: uuid.UUID, year: YearPath, actor: CurrentActor) -> ReadinessOut:
    with company_scope(actor, company_id) as (session, access):
        report = fiscal_close_controls.readiness(session, access, year)
        checks = [
            CloseCheckOut.model_validate(row).model_copy(update={
                "evidence_key": fiscal_close_controls.evidence_key(year, row),
            })
            for row in report.controls
        ]
        return ReadinessOut.model_validate(report).model_copy(update={"controls": tuple(checks)})


@router.post("/{year}/close-cases", status_code=status.HTTP_201_CREATED)
def create_close_case(
    company_id: uuid.UUID, year: YearPath, body: CloseCaseRequest, actor: CurrentActor,
) -> CloseCaseOut:
    with company_scope(actor, company_id) as (session, access):
        return CloseCaseOut.from_record(fiscal_close_cases.create(
            session, access, year, body.control, evidence_key=body.evidence_key,
            description=body.description, owner=body.owner_membership_id,
        ))


@router.get("/{year}/close-cases")
def close_cases(
    company_id: uuid.UUID, year: YearPath, actor: CurrentActor,
    offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[CloseCaseOut]:
    with company_scope(actor, company_id) as (session, access):
        return [CloseCaseOut.from_record(row) for row in fiscal_close_cases.cases(
            session, access, year, offset=offset, limit=limit,
        )]


@router.post("/close-cases/{case_id}/review")
def review_close_case(
    company_id: uuid.UUID, case_id: uuid.UUID, body: ReviewCloseCaseRequest, actor: CurrentActor,
) -> CloseCaseOut:
    with company_scope(actor, company_id) as (session, access):
        return CloseCaseOut.from_record(fiscal_close_cases.review(
            session, access, case_id, version=body.version, owner=body.owner_membership_id,
            status=body.status, note=body.note,
        ))


@router.get("/close-cases/{case_id}/history")
def close_case_history(
    company_id: uuid.UUID, case_id: uuid.UUID, actor: CurrentActor,
) -> list[CaseEventOut]:
    with company_scope(actor, company_id) as (session, access):
        return [CaseEventOut.model_validate(event) for event in fiscal_close_cases.history(
            session, access, case_id,
        )]


class CloseEvidenceOut(BaseModel):
    through_date: date
    controls: tuple[CloseCheckOut, ...]


@router.get("/{year}/closing-evidence/{journal_id}")
def closing_evidence(
    company_id: uuid.UUID,
    year: YearPath,
    journal_id: uuid.UUID,
    actor: CurrentActor,
) -> CloseEvidenceOut:
    with company_scope(actor, company_id) as (session, access):
        fiscal_carryforward.require_access(access)
        access.require("reports", "view")
        access.require("reconciliation", "view")
        record = journals.journal_detail(session, access, journal_id)
        operation = record.revision.operation or {}
        if (
            record.revision.fiscal_year != year
            or operation.get("workflow") != fiscal_carryforward.CLOSE
        ):
            raise NotFoundError("year-end closing review not found")
        return CloseEvidenceOut.model_validate(operation["reconciliation"])

class RangeLockRequest(BaseModel):
    fiscal_year: int
    start_date: date | None = None
    end_date: date | None = None
    start_sequence: int | None = Field(default=None, ge=1, le=999999999999999999)
    end_sequence: int | None = Field(default=None, ge=1, le=999999999999999999)
    reason: str = Field(min_length=1, max_length=500)


class RangeReopenRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class RangeLockOut(RangeLockRequest):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    actor_id: uuid.UUID
    created_at: datetime
    reopened_at: datetime | None = None
    reopened_by: uuid.UUID | None = None
    reopen_reason: str | None = None

    @field_serializer("start_sequence", "end_sequence")
    def serialize_sequence(self, value: int | None) -> str | None:
        return str(value) if value is not None else None


def _range_out(record: journal_range_locks.RangeRecord) -> RangeLockOut:
    return RangeLockOut.model_validate(record.lock).model_copy(
        update={
            "reopened_at": record.reopen.created_at if record.reopen else None,
            "reopened_by": record.reopen.actor_id if record.reopen else None,
            "reopen_reason": record.reopen.reason if record.reopen else None,
        }
    )


@router.get("/journal-ranges")
def list_journal_ranges(company_id: uuid.UUID, actor: CurrentActor) -> list[RangeLockOut]:
    with company_scope(actor, company_id) as (session, access):
        return [_range_out(record) for record in journal_range_locks.list_ranges(session, access)]


@router.post("/journal-ranges", status_code=201)
def create_journal_range(
    company_id: uuid.UUID, actor: CurrentActor, body: RangeLockRequest
) -> RangeLockOut:
    with company_scope(actor, company_id) as (session, access):
        values = body.model_dump(exclude={"fiscal_year"})
        return _range_out(
            journal_range_locks.create(session, access, year=body.fiscal_year, **values)
        )


@router.post("/journal-ranges/{lock_id}/reopen")
def reopen_journal_range(
    company_id: uuid.UUID,
    lock_id: uuid.UUID,
    actor: CurrentActor,
    body: RangeReopenRequest,
) -> RangeLockOut:
    with company_scope(actor, company_id) as (session, access):
        return _range_out(journal_range_locks.reopen(session, access, lock_id, body.reason))
