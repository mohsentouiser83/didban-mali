"""Versioned SQL migrations.

Migrations run with the owner role under an advisory lock. Applied files are
recorded with a checksum; a changed applied file stops the upgrade. The
restricted application role receives data privileges but owns nothing.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Connection, text

from didban.persistence.database import build_engine

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_FILE_PATTERN = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
_LOCK_KEY = 724_001
_ROLE_PATTERN = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def discover() -> list[Migration]:
    migrations: list[Migration] = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        match = _FILE_PATTERN.match(path.name)
        if match is None:
            raise MigrationError(f"invalid migration file name: {path.name}")
        migrations.append(Migration(match.group(1), path.name, path.read_text("utf-8")))
    versions = [m.version for m in migrations]
    if len(set(versions)) != len(versions):
        raise MigrationError("duplicate migration version")
    return migrations


def latest_version() -> str | None:
    migrations = discover()
    return migrations[-1].version if migrations else None


def current_version(connection: Connection) -> str | None:
    exists = connection.execute(text("SELECT to_regclass('public.schema_migrations')")).scalar()
    if exists is None:
        return None
    return connection.execute(text("SELECT max(version) FROM schema_migrations")).scalar()


def apply_migrations(owner_url: str, app_role: str) -> list[str]:
    """Apply pending migrations in one transaction. Returns applied versions."""
    if not _ROLE_PATTERN.match(app_role):
        raise MigrationError("invalid application role name")
    engine = build_engine(owner_url)
    applied_now: list[str] = []
    try:
        with engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})
            conn.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS schema_migrations ("
                    " version varchar(4) PRIMARY KEY,"
                    " name text NOT NULL,"
                    " checksum char(64) NOT NULL,"
                    " applied_at timestamptz NOT NULL DEFAULT now())"
                )
            )
            recorded = dict(
                conn.execute(text("SELECT version, checksum FROM schema_migrations")).all()
            )
            known = {m.version for m in discover()}
            unknown = sorted(set(recorded) - known)
            if unknown:
                raise MigrationError(f"database has unknown migrations: {unknown}")
            for migration in discover():
                if migration.version in recorded:
                    if recorded[migration.version] != migration.checksum:
                        raise MigrationError(f"applied migration changed: {migration.name}")
                    continue
                conn.exec_driver_sql(migration.sql, execution_options={"no_parameters": True})
                conn.execute(
                    text(
                        "INSERT INTO schema_migrations (version, name, checksum)"
                        " VALUES (:version, :name, :checksum)"
                    ),
                    {
                        "version": migration.version,
                        "name": migration.name,
                        "checksum": migration.checksum,
                    },
                )
                applied_now.append(migration.version)
            _grant_application_role(conn, app_role)
    finally:
        engine.dispose()
    return applied_now


def _grant_application_role(conn: Connection, role: str) -> None:
    quoted = conn.dialect.identifier_preparer.quote(role)
    statements = [
        f"GRANT USAGE ON SCHEMA public TO {quoted}",
        f"GRANT SELECT ON schema_migrations TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON outbox_messages TO {quoted}",
        f"GRANT EXECUTE ON FUNCTION didban_claim_outbox(integer, integer) TO {quoted}",
        f"GRANT SELECT, INSERT ON organizations TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON users TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON auth_sessions TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON companies TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON branches TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON memberships TO {quoted}",
        f"GRANT SELECT, INSERT, DELETE ON membership_branches TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON permission_overrides TO {quoted}",
        # The access audit trail is append-only for the application role.
        f"GRANT SELECT, INSERT ON access_audit_events TO {quoted}",
        f"GRANT EXECUTE ON FUNCTION didban_user_companies(uuid) TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON company_settings TO {quoted}",
        # Settings snapshots are append-only for the application role.
        f"GRANT SELECT, INSERT ON company_settings_versions TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON branch_tax_units TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON document_number_series TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON document_templates TO {quoted}",
        # The chart's template origin is fixed evidence once recorded.
        f"GRANT SELECT, INSERT ON company_charts TO {quoted}",
        # Accounts are deactivated, never deleted, by the application role.
        f"GRANT SELECT, INSERT, UPDATE ON chart_accounts TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON chart_account_roles TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_periods TO {quoted}",
        f"GRANT UPDATE (is_closed, version, updated_at) ON fiscal_periods TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_period_events TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_months TO {quoted}",
        f"GRANT UPDATE (is_closed, version, updated_at) ON fiscal_months TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_month_events TO {quoted}",
        f"GRANT SELECT, INSERT ON company_currencies TO {quoted}",
        f"GRANT UPDATE (name, default_rate_source, version, updated_by, updated_at) "
        f"ON company_currencies TO {quoted}",
        f"GRANT SELECT, INSERT ON master_data_records TO {quoted}",
        f"GRANT UPDATE (code, name, branch_id, unit, is_active, version, updated_by, updated_at) "
        f"ON master_data_records TO {quoted}",
        f"GRANT SELECT, INSERT ON trade_orders, trade_order_lines TO {quoted}",
        f"GRANT SELECT, INSERT ON trade_documents, trade_document_lines, "
        f"trade_document_matches TO {quoted}",
        f"GRANT SELECT, INSERT ON journals TO {quoted}",
        "GRANT UPDATE (current_version, number, sequence, posted_period_version, "
        "posted_month_version, "
        "approval, posted_by, posted_at) "
        f"ON journals TO {quoted}",
        f"GRANT SELECT, INSERT ON journal_versions, journal_lines TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_receipt_layers TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_invoice_payables, "
        f"purchase_invoice_allocations TO {quoted}",
        f"GRANT SELECT, INSERT ON sales_dispatch_postings, sales_dispatch_lines, "
        f"sales_dispatch_allocations TO {quoted}",
        f"GRANT SELECT, INSERT ON sales_invoice_receivables, sales_invoice_allocations TO {quoted}",
        f"GRANT SELECT, INSERT ON sales_invoice_delivery_obligations, "
        f"sales_invoice_delivery_allocations TO {quoted}",
        # Settlement requests and their posted effects are append-only.
        f"GRANT SELECT, INSERT ON settlements, settlement_postings, "
        f"settlement_allocations TO {quoted}",
        f"GRANT SELECT, INSERT ON workbook_imports, workbook_import_versions TO {quoted}",
        f"GRANT UPDATE (current_version, confirmed_at) ON workbook_imports TO {quoted}",
        f"GRANT SELECT, INSERT ON provider_requests, provider_request_events TO {quoted}",
        f"GRANT UPDATE (current_version) ON provider_requests TO {quoted}",
    ]
    for statement in statements:
        conn.exec_driver_sql(statement)
