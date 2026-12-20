"""Health probes and environment validation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from didban.http.app import create_app
from didban.persistence.migrator import latest_version
from didban.settings import Settings


def test_liveness_and_readiness() -> None:
    client = TestClient(create_app())
    assert client.get("/api/health/live").json() == {"status": "ok"}
    ready = client.get("/api/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {
        "status": "ok",
        "schema_version": latest_version(),
        "expected_schema_version": latest_version(),
    }


def test_readiness_reports_incompatible_schema(owner_engine) -> None:
    from sqlalchemy import text

    with owner_engine.begin() as conn:
        conn.execute(text("ALTER TABLE schema_migrations RENAME TO schema_migrations_hidden"))
    try:
        response = TestClient(create_app()).get("/api/health/ready")
    finally:
        with owner_engine.begin() as conn:
            conn.execute(text("ALTER TABLE schema_migrations_hidden RENAME TO schema_migrations"))
    assert response.status_code == 503
    assert response.json()["status"] == "schema_incompatible"


@pytest.mark.parametrize(
    ("env", "production", "origin"),
    [
        ("development", True, "https://didban.example"),
        ("production", False, "https://didban.example"),
        ("production", True, "http://didban.example"),
    ],
)
def test_unsafe_environment_combinations_are_rejected(env: str, production: bool,
                                                      origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(environment=env, production=production, web_origin=origin)


def test_production_settings_accept_https() -> None:
    settings = Settings(environment="production", production=True,
                        web_origin="https://didban.example")
    assert settings.production is True


def test_production_rejects_all_origins() -> None:
    with pytest.raises(ValidationError, match="DIDBAN_ALLOW_ALL_ORIGINS"):
        Settings(environment="production", production=True,
                 web_origin="https://didban.example", allow_all_origins=True)


def test_sqlite_is_rejected() -> None:
    from didban.persistence.database import build_engine

    with pytest.raises(ValueError, match="PostgreSQL only"):
        build_engine("sqlite:///x.db")


def test_openapi_is_disabled_in_production(monkeypatch) -> None:
    from didban.settings import get_settings

    monkeypatch.setenv("DIDBAN_ENVIRONMENT", "production")
    monkeypatch.setenv("DIDBAN_PRODUCTION", "true")
    monkeypatch.setenv("DIDBAN_WEB_ORIGIN", "https://didban.example")
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())
        assert client.get("/api/openapi.json").status_code == 404
        assert client.get("/api/docs").status_code == 404
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
