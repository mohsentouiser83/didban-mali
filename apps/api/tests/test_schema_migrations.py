"""Phase 2 tests for versioned schema migrations, readiness, and constraint coverage."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import MetaData, create_engine, inspect, text

from didban import db as database
from didban.migrations import MIGRATIONS, list_applied_versions
from didban.models import Base

KNOWN_NON_COMPOSITE_TENANT_FKS: frozenset[tuple[str, tuple[str, ...], str]] = frozenset(
    {
        ("accounting_operations", ("draft_id",), "accounting_drafts"),
        ("bot_extraction_attempts", ("intake_id",), "bot_intakes"),
        ("bot_extraction_proposals", ("attempt_id",), "bot_extraction_attempts"),
        ("bot_extraction_proposals", ("intake_id",), "bot_intakes"),
        ("bot_extraction_reviews", ("proposal_id",), "bot_extraction_proposals"),
        ("bot_extraction_reviews", ("source_file_id",), "source_files"),
        ("bot_notification_deliveries", ("preference_id",), "bot_notification_preferences"),
        ("dimension_allocations", ("line_id",), "journal_lines"),
        ("operation_learning_corrections", ("journal_id",), "native_journals"),
        ("operation_learning_corrections", ("operation_id",), "accounting_operations"),
        ("operation_learning_events", ("operation_id",), "accounting_operations"),
        ("operation_learning_events", ("pattern_id",), "operation_learning_patterns"),
        ("operation_learning_patterns", ("operation_id",), "accounting_operations"),
        ("processing_sessions", ("period_id",), "financial_periods"),
        ("report_approvals", ("report_id",), "reports"),
    }
)


def _sqlite_engine(db_path: Path):
    return create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})


def test_production_readiness_rejects_empty_db_without_create_all(tmp_path: Path, monkeypatch):
    engine = _sqlite_engine(tmp_path / "empty.db")
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database.settings, "production", True)
    try:
        # Mock dialect check only for readiness path test; production still requires migrate first
        with pytest.raises(RuntimeError, match="Production requires PostgreSQL"):
            database.initialize()

        # Verify _prepare_schema(upgrade=False) directly on empty DB does not create tables
        monkeypatch.setattr(database.settings, "production", False)
        with pytest.raises(RuntimeError, match="Database is not initialized"):
            database._prepare_schema(upgrade=False)
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_fresh_migration_from_empty_db_and_idempotent_rerun(tmp_path: Path, monkeypatch):
    engine = _sqlite_engine(tmp_path / "fresh.db")
    monkeypatch.setattr(database, "engine", engine)
    try:
        database.migrate_schema()
        database._prepare_schema(upgrade=False)

        with engine.connect() as conn:
            version = conn.scalar(text("SELECT version FROM didban_schema_version WHERE id = 1"))
            applied = list_applied_versions(conn)
            count = conn.scalar(text("SELECT COUNT(*) FROM didban_schema_migrations"))
        assert version == database.SCHEMA_VERSION
        assert applied == {step.version for step in MIGRATIONS}
        assert count == len(MIGRATIONS)

        # Idempotent second run
        database.migrate_schema()
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT COUNT(*) FROM didban_schema_migrations")) == len(MIGRATIONS)
    finally:
        engine.dispose()


def test_populated_db_upgrade_preserves_financial_data(tmp_path: Path, monkeypatch):
    engine = _sqlite_engine(tmp_path / "populated.db")
    old_metadata = MetaData()
    for table in Base.metadata.sorted_tables:
        table.to_metadata(old_metadata)

    # Simulate an older installed schema missing v6/v7 additive columns and v9 table
    if "payroll_rate_sets" in old_metadata.tables:
        old_metadata.remove(old_metadata.tables["payroll_rate_sets"])
    old_units = old_metadata.tables["inventory_units"]
    old_units._columns.remove(old_units.c.parent_id)
    old_drafts = old_metadata.tables["accounting_drafts"]
    old_drafts._columns.remove(old_drafts.c.reference_number)
    old_drafts._columns.remove(old_drafts.c.document_number)

    old_metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text(database.SCHEMA_TABLE_DDL))
        conn.execute(text("INSERT INTO didban_schema_version (id, version) VALUES (1, 5)"))
        conn.execute(
            text(
                "INSERT INTO users (id, email, name, password_hash, installation_admin, active, created_at) "
                "VALUES ('u1', 'u1@example.com', 'کاربر تست', 'hash', 0, 1, '2026-01-01T00:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO companies (id, name, timezone, business_mode, allow_negative_inventory, version, created_at) "
                "VALUES ('c1', 'شرکت نمونه', 'Asia/Tehran', 'trading', 0, 1, '2026-01-01T00:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO financial_periods (id, company_id, name, start, \"end\", payroll_rates, version, created_at) "
                "VALUES ('p1', 'c1', '۱۴۰۵', '2026-03-21', '2027-03-20', '{}', 1, '2026-01-01T00:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO inventory_units (id, company_id, name, created_at) "
                "VALUES ('unit1', 'c1', 'کارتن', '2026-01-01T00:00:00')"
            )
        )

    monkeypatch.setattr(database, "engine", engine)
    try:
        with pytest.raises(RuntimeError, match="python -m didban.migrate"):
            database._prepare_schema(upgrade=False)

        database.migrate_schema()
        database._prepare_schema(upgrade=False)

        assert "parent_id" in {c["name"] for c in inspect(engine).get_columns("inventory_units")}
        assert "reference_number" in {c["name"] for c in inspect(engine).get_columns("accounting_drafts")}
        with engine.connect() as conn:
            unit_name = conn.scalar(text("SELECT name FROM inventory_units WHERE id = 'unit1'"))
            company_name = conn.scalar(text("SELECT name FROM companies WHERE id = 'c1'"))
            period_start = conn.scalar(text("SELECT start FROM financial_periods WHERE id = 'p1'"))
            assert unit_name == "کارتن"
            assert company_name == "شرکت نمونه"
            assert str(period_start) == str(date(2026, 3, 21))
            assert list_applied_versions(conn) == {step.version for step in MIGRATIONS}
    finally:
        engine.dispose()


def test_rls_immutable_and_tenant_fk_invariants():
    statements = "\n".join(database.postgres_security_statements())
    immutable = set(database.resolve_immutable_tables())
    non_composite: set[tuple[str, tuple[str, ...], str]] = set()

    for table in Base.metadata.sorted_tables:
        if "company_id" in table.c:
            assert f"CREATE POLICY tenant_isolation ON {table.name}" in statements
        for fk in table.foreign_key_constraints:
            cols = tuple(el.parent.name for el in fk.elements)
            if "company_id" in fk.referred_table.c and "company_id" not in cols:
                non_composite.add((table.name, cols, fk.referred_table.name))

    for mapper in Base.registry.mappers:
        cls = getattr(mapper, "class_", None)
        if cls and getattr(cls, "__immutable_fact__", False):
            assert mapper.local_table.name in immutable

    new_non_composite = non_composite - KNOWN_NON_COMPOSITE_TENANT_FKS
    assert not new_non_composite, f"New non-composite tenant FKs detected: {sorted(new_non_composite)}"
