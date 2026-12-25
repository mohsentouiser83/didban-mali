"""Session cookies, the current actor, and cross-site request protection."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Annotated, Final

from fastapi import Depends, Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response as StarletteResponse

from didban.access import service
from didban.access.service import Actor
from didban.http.activity_middleware import attribute
from didban.http.errors import ApiError, error_response
from didban.persistence.database import transaction
from didban.settings import get_settings

SESSION_COOKIE: Final = "didban_session"
REQUEST_HEADER: Final = "X-Didban-Request"
_SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})


def set_session_cookie(response: Response, token: str, expires_at: datetime) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(service.SESSION_ABSOLUTE_LIFETIME.total_seconds()),
        expires=expires_at + service.SESSION_ABSOLUTE_LIFETIME - service.SESSION_IDLE_TIMEOUT,
        httponly=True,
        secure=get_settings().production,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, secure=get_settings().production, samesite="lax"
    )


def current_actor(request: Request) -> Actor:
    token = request.cookies.get(SESSION_COOKIE)
    with transaction() as session:
        actor = service.resolve_session(session, token)
    if actor is None:
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "unauthenticated", "sign in required")
    attribute(request, actor.user_id)
    return actor


CurrentActor = Annotated[Actor, Depends(current_actor)]


class CrossSiteGuard(BaseHTTPMiddleware):
    """Reject state-changing requests that do not come from the web origin.

    Browsers send ``Origin`` on cross-origin writes. Same-origin clients without
    an ``Origin`` header must send ``X-Didban-Request``, which a cross-site form
    cannot set.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[StarletteResponse]],
    ) -> StarletteResponse:
        if request.method not in _SAFE_METHODS and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            allowed = (
                get_settings().allow_all_origins or origin == get_settings().web_origin
                if origin
                else bool(request.headers.get(REQUEST_HEADER))
            )
            if not allowed:
                return error_response(
                    status.HTTP_403_FORBIDDEN, "cross_site_request", "request origin rejected"
                )
        return await call_next(request)
