"""Company-scoped read-only derived analysis insights over frozen native publications."""

from typing import Literal

from fastapi import APIRouter, Request

from .. import analysis_insight_service as service
from ..http import C, access

router = APIRouter()
P = C + "/analysis-insights"


@router.get(P)
def list_items(
    company_id: str,
    request: Request,
    source_type: Literal["native_statement", "native_forecast"] | None = None,
    kind: str | None = None,
    period_id: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
):
    with access(request, company_id) as (db, _user, _member):
        return service.list_insights(db, company_id, source_type, kind, period_id, limit, cursor)


@router.get(P + "/current")
def current(company_id: str, request: Request, period_id: str | None = None):
    with access(request, company_id) as (db, _user, _member):
        return service.current(db, company_id, period_id)


@router.get(P + "/{insight_id}")
def detail(company_id: str, insight_id: str, request: Request):
    with access(request, company_id) as (db, _user, _member):
        return service.detail(db, company_id, insight_id)
