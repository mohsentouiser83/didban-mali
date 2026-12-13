"""Liveness and readiness probes."""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from didban.persistence.database import get_engine
from didban.persistence.migrator import current_version, latest_version

router = APIRouter(prefix="/api/health", tags=["health"])


class Liveness(BaseModel):
    status: str


class Readiness(BaseModel):
    status: str
    schema_version: str | None
    expected_schema_version: str | None


@router.get("/live", response_model=Liveness)
def live() -> Liveness:
    return Liveness(status="ok")


@router.get("/ready", response_model=Readiness)
def ready(response: Response) -> Readiness:
    expected = latest_version()
    try:
        with get_engine().connect() as conn:
            current = current_version(conn)
    except SQLAlchemyError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Readiness(status="database_unavailable", schema_version=None,
                         expected_schema_version=expected)
    if current != expected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Readiness(status="schema_incompatible", schema_version=current,
                         expected_schema_version=expected)
    return Readiness(status="ok", schema_version=current, expected_schema_version=expected)
