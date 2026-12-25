"""Capture attributed API outcomes without copying request or response content."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from didban.access import activity
from didban.persistence.database import transaction

logger = logging.getLogger(__name__)
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"})


def attribute(request: Request, actor_id: uuid.UUID, channel: str = "application") -> None:
    request.state.activity_actor = actor_id
    request.state.activity_channel = channel


def _record(request: Request, status_code: int) -> None:
    actor_id = getattr(request.state, "activity_actor", None)
    if request.method not in _METHODS:
        return
    path = getattr(request.scope.get("route"), "path", "")
    auth_entry = path in {"/api/auth/login", "/api/auth/logout", "/api/setup"}
    gateway = path.startswith("/api/companies/") and "/{channel}/gateway/" in path
    if not (actor_id or auth_entry or gateway):
        return
    if not path.startswith("/api/"):
        return
    company_id = request.path_params.get("company_id")
    try:
        company_id = uuid.UUID(str(company_id)) if company_id else None
    except ValueError:
        company_id = None
    channel = getattr(request.state, "activity_channel", "application")
    if gateway:
        requested = request.path_params.get("channel")
        if requested in ("telegram", "bale"):
            channel = requested
    try:
        with transaction() as session:
            activity.record(
                session,
                actor_id=actor_id,
                company_id=company_id,
                channel=channel,
                operation=path,
                method=request.method,
                status_code=status_code,
            )
    except SQLAlchemyError:
        # The business transaction may already have committed. Keep its actual
        # response and report the logging failure without database parameters.
        logger.error("Unable to persist system activity")


class ActivityMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            response = await call_next(request)
        except Exception:
            await run_in_threadpool(_record, request, 500)
            raise
        await run_in_threadpool(_record, request, response.status_code)
        return response
