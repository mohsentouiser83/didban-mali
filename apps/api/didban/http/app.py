"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from didban.http import (
    access_routes,
    chart_routes,
    check_routes,
    commitment_routes,
    company_routes,
    fixed_asset_routes,
    fx_rate_routes,
    health,
    inventory_operations_routes,
    inventory_report_routes,
    inventory_reservation_routes,
    invoice_posting_routes,
    journal_routes,
    liquidity_routes,
    master_data_routes,
    payroll_routes,
    period_close_package_routes,
    period_routes,
    purchase_budget_routes,
    purchase_cost_routes,
    purchase_requisition_routes,
    purchase_return_routes,
    receipt_posting_routes,
    reconciliation_routes,
    sales_dispatch_posting_routes,
    sales_invoice_posting_routes,
    sales_return_routes,
    settlement_routes,
    stage2_routes,
    stocktake_routes,
    tax_routes,
    trade_document_routes,
    trade_order_routes,
    treasury_document_routes,
    treasury_routes,
    workbook_export_routes,
    workbook_routes,
)
from didban.http.errors import install_error_handlers
from didban.http.security import REQUEST_HEADER, CrossSiteGuard
from didban.settings import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Didban Mali API",
        version="0.1.0",
        docs_url=None if settings.production else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.production else "/api/openapi.json",
    )
    app.add_middleware(CrossSiteGuard)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.web_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "Content-Type",
            "Idempotency-Key",
            "X-Didban-Company",
            "X-Didban-Source-Name",
            REQUEST_HEADER,
        ],
    )
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(period_routes.router)
    app.include_router(period_close_package_routes.router)
    app.include_router(workbook_routes.router)
    app.include_router(inventory_report_routes.router)
    app.include_router(workbook_export_routes.router)
    for router in (
        *access_routes.ROUTERS,
        *company_routes.ROUTERS,
        *chart_routes.ROUTERS,
        *master_data_routes.ROUTERS,
        payroll_routes.router,
        *journal_routes.ROUTERS,
        *invoice_posting_routes.ROUTERS,
        *fx_rate_routes.ROUTERS,
        fixed_asset_routes.router,
        *inventory_reservation_routes.ROUTERS,
        *inventory_operations_routes.ROUTERS,
        purchase_budget_routes.router,
        *purchase_cost_routes.ROUTERS,
        purchase_requisition_routes.router,
        purchase_return_routes.router,
        *receipt_posting_routes.ROUTERS,
        *reconciliation_routes.ROUTERS,
        *sales_dispatch_posting_routes.ROUTERS,
        *sales_invoice_posting_routes.ROUTERS,
        sales_return_routes.router,
        *settlement_routes.ROUTERS,
        *stage2_routes.ROUTERS,
        stocktake_routes.router,
        tax_routes.router,
        *trade_document_routes.ROUTERS,
        *trade_order_routes.ROUTERS,
        *treasury_routes.ROUTERS,
        liquidity_routes.router,
        treasury_document_routes.router,
        check_routes.router,
        commitment_routes.router,
    ):
        app.include_router(router)
    return app
