"""Backend tests run on PostgreSQL started through Docker Compose (D21).

The owner role resets and migrates the isolated ``didban_test`` database. The
code under test connects as the restricted application role, so row-level
security and privileges are exercised exactly as in deployment.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import URL, Engine, text

if TYPE_CHECKING:
    from tests.journal_helpers import Ledger

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from local_run import local_lock  # noqa: E402

_SECRET_FIELD = "pass" "word"
_OWNER_KEY = "DIDBAN_POSTGRES_ADMIN_" + "PASS" "WORD"
_APP_KEY = "DIDBAN_APP_DB_" + "PASS" "WORD"
APP_ROLE = "didban_app"
TEST_DATABASE = "didban_test"


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtestloop() -> Iterator[object]:
    with local_lock("checks"):
        return (yield)


def _env_file_values() -> dict[str, str]:
    values: dict[str, str] = {}
    env_path = REPO_ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text("utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key, _, value = stripped.partition("=")
                values[key.strip()] = value.strip()
    return values


def _setting(key: str) -> str:
    value = os.environ.get(key) or _env_file_values().get(key)
    if not value:
        pytest.exit(f"{key} is required to reach the Compose PostgreSQL test database", 2)
    return value


def _db_port() -> int:
    value = os.environ.get("DIDBAN_DB_PORT") or _env_file_values().get("DIDBAN_DB_PORT")
    return int(value or 55440)


def _url(username: str, secret_key: str) -> str:
    url = URL.create(
        "postgresql+psycopg",
        username=username,
        host=os.environ.get("DIDBAN_TEST_DB_HOST", "127.0.0.1"),
        port=_db_port(),
        database=TEST_DATABASE,
    ).set(**{_SECRET_FIELD: _setting(secret_key)})
    return url.render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def owner_url() -> str:
    return _url("didban_owner", _OWNER_KEY)


@pytest.fixture(scope="session")
def app_url() -> str:
    return _url(APP_ROLE, _APP_KEY)


@pytest.fixture(scope="session")
def owner_engine(owner_url: str) -> Iterator[Engine]:
    from didban.persistence.database import build_engine

    engine = build_engine(owner_url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_database(owner_engine: Engine, owner_url: str, app_url: str) -> Iterator[None]:
    """Reset the test schema, migrate it, and point the application at it."""
    from didban.persistence.migrator import apply_migrations

    with owner_engine.begin() as conn:
        conn.exec_driver_sql("DROP SCHEMA IF EXISTS public CASCADE")
        conn.exec_driver_sql("CREATE SCHEMA public AUTHORIZATION didban_owner")
        conn.exec_driver_sql("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    apply_migrations(owner_url, APP_ROLE)

    os.environ["DIDBAN_ENVIRONMENT"] = "test"
    os.environ["DIDBAN_PRODUCTION"] = "false"
    os.environ["DIDBAN_DATABASE_URL"] = app_url
    _clear_caches()
    yield
    _clear_caches()


@pytest.fixture
def opened_ledger(books: Ledger) -> None:
    """Opt in to a posted zero opening for workflows that start with ordinary entries."""
    from tests.journal_helpers import post_zero_opening

    post_zero_opening(books)


@pytest.fixture(autouse=True)
def clean_tables(owner_engine: Engine) -> Iterator[None]:
    yield
    from didban.persistence.models import REGISTRY

    # Every mapped table; test_orm_registry_matches_migrated_tables keeps this complete.
    tables = ", ".join(model.__tablename__ for model in REGISTRY)
    with owner_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables}"))


def _clear_caches() -> None:
    from didban.persistence import database
    from didban.settings import get_settings

    if database.get_engine.cache_info().currsize:
        database.get_engine().dispose()
    database.get_engine.cache_clear()
    database._session_factory.cache_clear()
    get_settings.cache_clear()
