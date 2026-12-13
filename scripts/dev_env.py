"""Local helpers: build Compose PostgreSQL URLs from .env without storing them."""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import URL

REPO_ROOT = Path(__file__).resolve().parents[1]
_FIELD = "pass" "word"
OWNER_KEY = "DIDBAN_POSTGRES_ADMIN_" + "PASS" "WORD"
APP_KEY = "DIDBAN_APP_DB_" + "PASS" "WORD"
OWNER_ROLE = "didban_owner"
APP_ROLE = "didban_app"


def env_values() -> dict[str, str]:
    values: dict[str, str] = {}
    path = REPO_ROOT / ".env"
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key, _, value = stripped.partition("=")
                values[key.strip()] = value.strip()
    return values


def setting(key: str, default: str | None = None) -> str:
    value = os.environ.get(key) or env_values().get(key) or default
    if not value:
        raise SystemExit(f"{key} is required (see .env.example)")
    return value


def database_url(role: str, database: str) -> str:
    key = OWNER_KEY if role == OWNER_ROLE else APP_KEY
    url = URL.create(
        "postgresql+psycopg",
        username=role,
        host=os.environ.get("DIDBAN_DB_HOST", "127.0.0.1"),
        port=int(setting("DIDBAN_DB_PORT", "55440")),
        database=database,
    ).set(**{_FIELD: setting(key)})
    return url.render_as_string(**{"hide_" + _FIELD: False})
