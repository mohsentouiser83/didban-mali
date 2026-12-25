"""Installation administrator views and downloads for system activity."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from didban.access import activity
from didban.http.errors import ApiError
from didban.http.security import CurrentActor
from didban.http.workbook_export_routes import DOWNLOAD_RESPONSES, pdf_file
from didban.http.workbook_routes import workbook_file
from didban.persistence.database import transaction
from didban.workbooks import exports

router = APIRouter(prefix="/api/system-logs", tags=["system logs"])


class Filters(BaseModel):
    actor_email: str | None = Field(default=None, max_length=254)
    company_name: str | None = Field(default=None, max_length=200)
    operation: str | None = Field(default=None, max_length=300)
    channel: Literal["application", "telegram", "bale", "system"] | None = None
    method: Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"] | None = None
    status_code: int | None = Field(default=None, ge=100, le=599)
    start_date: date | None = None
    end_date: date | None = None
    search: str | None = Field(default=None, max_length=300)

    def criteria(self) -> activity.ActivityFilters:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ApiError(422, "invalid_input", "invalid date range", field="end_date")
        return activity.ActivityFilters(**self.model_dump(include=Filters.model_fields.keys()))


class PageFilters(Filters):
    before_time: datetime | None = None
    before_id: uuid.UUID | None = None
    limit: int = Field(default=50, ge=1, le=100)


class ExportFilters(Filters):
    format: Literal["xlsx", "pdf"] = "xlsx"


class Cursor(BaseModel):
    before_time: datetime
    before_id: uuid.UUID


class Page(BaseModel):
    rows: list[activity.Entry]
    next: Cursor | None


@router.get("", response_model=Page)
def list_logs(
    actor: CurrentActor, filters: Annotated[PageFilters, Query()], response: Response
) -> Page:
    before = None
    if filters.before_time is not None and filters.before_id is not None:
        if filters.before_time.tzinfo is None:
            raise ApiError(422, "invalid_input", "cursor requires a time zone", field="before_time")
        before = (filters.before_time, filters.before_id)
    elif filters.before_time is not None or filters.before_id is not None:
        raise ApiError(422, "invalid_input", "incomplete pagination cursor")
    with transaction() as session:
        with activity.entries(
            session, actor, filters.criteria(), limit=filters.limit + 1, before=before
        ) as entries:
            rows = list(entries)
    next_page = None
    if len(rows) > filters.limit:
        rows.pop()
        next_page = Cursor(before_time=rows[-1].created_at, before_id=rows[-1].id)
    response.headers["Cache-Control"] = "private, no-store"
    return Page(rows=rows, next=next_page)


@router.get("/export", response_class=Response, responses=DOWNLOAD_RESPONSES)
def export_logs(
    actor: CurrentActor,
    filters: Annotated[ExportFilters, Query()],
) -> Response:
    with transaction() as session, activity.entries(session, actor, filters.criteria()) as entries:
        table = exports.ExportTable(
            ("زمان (تهران)", "کاربر", "شرکت", "کانال", "عملیات", "روش", "کد پاسخ"),
            (
                (
                    row.created_at.astimezone(activity.TEHRAN).strftime("%Y-%m-%d %H:%M:%S"),
                    row.actor_email
                    or ("سامانه" if row.channel == "system" else activity.ANONYMOUS),
                    row.company_name or "نصب",
                    activity.CHANNEL_LABELS[row.channel],
                    row.operation,
                    row.method,
                    row.status_code,
                )
                for row in entries
            ),
        )
        if filters.format == "xlsx":
            return workbook_file("didban-system-logs.xlsx", exports.xlsx(table))
        return pdf_file(
            kind="system-logs", table=table, context="دیدبان مالی", title="لاگ‌های سامانه"
        )
