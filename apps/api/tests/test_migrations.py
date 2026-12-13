"""Versioned migrations and the restricted application role."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from didban.persistence.database import get_engine
from didban.persistence.migrator import (
    MigrationError,
    apply_migrations,
    current_version,
    latest_version,
)


def test_schema_is_current() -> None:
    with get_engine().connect() as conn:
        assert current_version(conn) == latest_version()


def test_rerun_applies_nothing(owner_url: str) -> None:
    assert apply_migrations(owner_url, "didban_app") == []


def test_changed_applied_migration_stops_upgrade(owner_engine, owner_url: str) -> None:
    with owner_engine.begin() as conn:
        original = conn.execute(
            text("SELECT checksum FROM schema_migrations WHERE version = '0001'")
        ).scalar_one()
        conn.execute(
            text("UPDATE schema_migrations SET checksum = repeat('0', 64) WHERE version = '0001'")
        )
    try:
        with pytest.raises(MigrationError, match="applied migration changed"):
            apply_migrations(owner_url, "didban_app")
    finally:
        with owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE schema_migrations SET checksum = :c WHERE version = '0001'"),
                {"c": original},
            )


def test_invalid_role_name_is_rejected(owner_url: str) -> None:
    with pytest.raises(MigrationError):
        apply_migrations(owner_url, "didban_app; DROP TABLE x")


def test_application_role_is_restricted() -> None:
    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole"
                " FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
        assert tuple(row) == (False, False, False, False)
        owner = conn.execute(
            text("SELECT tableowner FROM pg_tables WHERE tablename = 'outbox_messages'")
        ).scalar_one()
        assert owner != "didban_app"


def test_application_role_cannot_change_schema() -> None:
    with get_engine().connect() as conn, pytest.raises(ProgrammingError):
        conn.execute(text("CREATE TABLE intruder (id int)"))


def test_application_role_cannot_delete_outbox_history() -> None:
    with get_engine().connect() as conn, pytest.raises(ProgrammingError):
        conn.execute(text("DELETE FROM outbox_messages"))
