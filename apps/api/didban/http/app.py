"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from didban.http import (
    access_routes,
    chart_routes,
    company_routes,
    health,
    invoice_posting_routes,
    journal_routes,
    master_data_routes,
    period_routes,
    receipt_posting_routes,
    sales_dispatch_posting_routes,
    sales_invoice_posting_routes,
    settlement_routes,
    trade_document_routes,
    trade_order_routes,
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
            "Content-Type", "Idempotency-Key", "X-Didban-Company", "X-Didban-Source-Name",
            REQUEST_HEADER,
        ],
    )
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(period_routes.router)
    app.include_router(workbook_routes.router)
    app.include_router(workbook_export_routes.router)
    for router in (
        *access_routes.ROUTERS,
        *company_routes.ROUTERS,
        *chart_routes.ROUTERS,
        *master_data_routes.ROUTERS,
        *journal_routes.ROUTERS,
        *invoice_posting_routes.ROUTERS,
        *receipt_posting_routes.ROUTERS,
        *sales_dispatch_posting_routes.ROUTERS,
        *sales_invoice_posting_routes.ROUTERS,
        *settlement_routes.ROUTERS,
        *trade_document_routes.ROUTERS,
        *trade_order_routes.ROUTERS,
    ):
        app.include_router(router)
    return app
