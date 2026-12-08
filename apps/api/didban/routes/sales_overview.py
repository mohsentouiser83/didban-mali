"""HTTP route for sales overview reporting."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Query, Request

from .. import sales_overview_service as service
from ..http import C, access
from ..sales_overview_schemas import SalesOverviewResponse

router = APIRouter()


@router.get(C + "/reports/sales-overview", response_model=SalesOverviewResponse)
def sales_overview(
    company_id: str,
    request: Request,
    period_id: str | None = Query(None, min_length=1, max_length=36),
    date_from: date | None = None,
    date_to: date | None = None,
    settlement_type: Literal["cash", "on_account", "mixed"] | None = None,
    payment_mode: Literal["cash", "non_cash"] | None = None,
    counterparty_id: str | None = Query(None, min_length=1, max_length=36),
    item_id: str | None = Query(None, min_length=1, max_length=36),
    warehouse_id: str | None = Query(None, min_length=1, max_length=36),
):
    with access(request, company_id) as (db, _u, _m):
        return service.get_sales_overview(
            db,
            company_id,
            period_id=period_id,
            date_from=date_from,
            date_to=date_to,
            settlement_type=settlement_type,
            payment_mode=payment_mode,
            counterparty_id=counterparty_id,
            item_id=item_id,
            warehouse_id=warehouse_id,
        )
