"""Complete exports for inventory, reconciliation, payroll and monthly periods."""

# ruff: noqa: RUF001 - intentional Persian localization

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response

from didban.http.access_routes import company_scope
from didban.http.inventory_report_routes import StockQuery
from didban.http.payroll_routes import FiscalMonth, FiscalYear
from didban.http.reconciliation_routes import ISODate as StatementDate
from didban.http.security import CurrentActor
from didban.http.treasury_routes import ISODate
from didban.http.workbook_export_routes import DOWNLOAD_RESPONSES, ExportFormat, company_file
from didban.inventory.reports import StockWatchAlert
from didban.reconciliation import service as reconciliation
from didban.settlement import service as settlements
from didban.treasury import checks
from didban.workbooks import control_exports, preview_exports, treasury_exports
from didban.workbooks.targets import Kind as ImportKind

router = APIRouter(prefix="/api/companies/{company_id}/exports", tags=["table exports"])


@router.get(
    "/imports/{kind}/{import_id}/preview", response_class=Response, responses=DOWNLOAD_RESPONSES
)
def import_preview(
    company_id: uuid.UUID,
    kind: ImportKind,
    import_id: uuid.UUID,
    actor: CurrentActor,
    version: Annotated[int | None, Query(ge=1)] = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = preview_exports.preview_table(session, access, kind, import_id, version)
        return company_file(
            session,
            company_id,
            "workbook-preview",
            "پیش‌نمایش ردیف‌های فایل اکسل",
            table,
            file_format,
        )


@router.get("/inventory/stock-watch", response_class=Response, responses=DOWNLOAD_RESPONSES)
def stock_watch(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: StockQuery,
    as_of: date,
    idle_days: Annotated[int, Query(ge=1)],
    expiry_days: Annotated[int, Query(ge=0)],
    alert: StockWatchAlert | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.stock_watch(
            session, access, filters, as_of=as_of, idle_days=idle_days,
            expiry_days=expiry_days, alert=alert
        )
        return company_file(
            session, company_id, "stock-watch", "پایش گردش و انقضای موجودی", table, file_format
        )


@router.get("/inventory/{report}", response_class=Response, responses=DOWNLOAD_RESPONSES)
def inventory(
    company_id: uuid.UUID,
    actor: CurrentActor,
    filters: StockQuery,
    report: control_exports.StockReport,
    start_date: date | None = None,
    end_date: date | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.inventory_table(
            session,
            access,
            report,
            filters,
            start=start_date,
            end=end_date,
        )
        title = "ماندهٔ موجودی" if report == "balances" else "کاردکس موجودی"
        return company_file(session, company_id, f"inventory-{report}", title, table, file_format)


@router.get("/reconciliation/bank-lines", response_class=Response, responses=DOWNLOAD_RESPONSES)
def bank_lines(
    company_id: uuid.UUID,
    actor: CurrentActor,
    bank_account_id: uuid.UUID | None = None,
    line_status: Annotated[reconciliation.Status | None, Query(alias="status")] = None,
    through_value_date: date | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.bank_lines(
            session,
            access,
            bank_account_id,
            status=line_status,
            through_date=through_value_date,
        )
        return company_file(
            session, company_id, "bank-lines", "ردیف‌های صورت‌حساب بانکی", table, file_format
        )


@router.get("/reconciliation/open-items", response_class=Response, responses=DOWNLOAD_RESPONSES)
def bank_open_items(
    company_id: uuid.UUID,
    actor: CurrentActor,
    bank_account_id: uuid.UUID,
    through_value_date: Annotated[StatementDate | None, Query()] = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.bank_open_items(
            session, access, bank_account_id, through_date=through_value_date
        )
        return company_file(
            session, company_id, "bank-lines", "اقلام باز صورت‌حساب بانکی", table, file_format
        )


@router.get("/treasury/checks", response_class=Response, responses=DOWNLOAD_RESPONSES)
def export_checks(
    company_id: uuid.UUID,
    actor: CurrentActor,
    due_from: Annotated[ISODate | None, Query()] = None,
    due_through: Annotated[ISODate | None, Query()] = None,
    direction: checks.Direction | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = treasury_exports.check_register(
            session,
            access,
            due_from=due_from,
            due_through=due_through,
            direction=direction,
        )
        return company_file(session, company_id, "check-register", "دفتر چک‌ها", table, file_format)


@router.get("/treasury/checkbooks", response_class=Response, responses=DOWNLOAD_RESPONSES)
def export_checkbooks(
    company_id: uuid.UUID,
    actor: CurrentActor,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = treasury_exports.checkbooks(session, access)
        return company_file(session, company_id, "checkbooks", "دسته‌چک‌ها", table, file_format)


@router.get(
    "/settlements/{direction}/open-items", response_class=Response, responses=DOWNLOAD_RESPONSES
)
def settlement_open_items(
    company_id: uuid.UUID,
    actor: CurrentActor,
    direction: settlements.Direction,
    as_of: date,
    counterparty_id: uuid.UUID | None = None,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = treasury_exports.settlement_open_items(
            session,
            access,
            direction=direction,
            as_of=as_of,
            counterparty_id=counterparty_id,
        )
        title = "مطالبات باز" if direction == "receipt" else "بدهی‌های باز"
        return company_file(session, company_id, "settlement-open-items", title, table, file_format)


@router.get(
    "/payroll/employees/{employee_id}/agreements",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def payroll_agreements(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    actor: CurrentActor,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.payroll_agreements(session, access, employee_id)
        return company_file(
            session, company_id, "payroll-agreements", "قرارداد‌های کار", table, file_format
        )


@router.get(
    "/payroll/employees/{employee_id}/attendance",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def payroll_attendance(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    actor: CurrentActor,
    start_date: Annotated[ISODate, Query()],
    end_date: Annotated[ISODate, Query()],
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.payroll_attendance(
            session, access, employee_id, start_date, end_date
        )
        return company_file(
            session, company_id, "payroll-attendance", "کارکرد پرسنل", table, file_format
        )


@router.get(
    "/payroll/employees/{employee_id}/payslips/{year}/{month}/payments",
    response_class=Response,
    responses=DOWNLOAD_RESPONSES,
)
def payroll_payments(
    company_id: uuid.UUID,
    employee_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    actor: CurrentActor,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.payroll_payments(session, access, employee_id, year, month)
        return company_file(
            session, company_id, "payroll-payments", "پرداخت‌های حقوق", table, file_format
        )


@router.get("/periods/{year}/months", response_class=Response, responses=DOWNLOAD_RESPONSES)
def fiscal_months(
    company_id: uuid.UUID,
    year: FiscalYear,
    actor: CurrentActor,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.fiscal_months(session, access, year)
        return company_file(session, company_id, "fiscal-months", "ماه‌های مالی", table, file_format)


@router.get(
    "/periods/{year}/months/{month}/history", response_class=Response, responses=DOWNLOAD_RESPONSES
)
def fiscal_month_history(
    company_id: uuid.UUID,
    year: FiscalYear,
    month: FiscalMonth,
    actor: CurrentActor,
    file_format: ExportFormat = "xlsx",
) -> Response:
    with company_scope(actor, company_id, consistent_snapshot=True) as (session, access):
        table = control_exports.fiscal_month_history(session, access, year, month)
        return company_file(
            session, company_id, "fiscal-month-history", "تاریخچهٔ قفل ماه مالی", table, file_format
        )
