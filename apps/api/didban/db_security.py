"""PostgreSQL RLS, immutable fact triggers, and Money column/constraint guards."""

from sqlalchemy import CheckConstraint, inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.schema import AddConstraint

from .models import Base

IMMUTABLE = (
    "numbering_assignments",
    "personnel_records",
    "reconciliation_runs",
    "reconciliation_decisions",
    "model_tariffs",
    "installation_audit_events",
    "source_rows",
    "interpretations",
    "audit_events",
    "journal_lines",
    "bank_movements",
    "invoices",
    "settlements",
    "invoice_snapshots",
    "result_manifests",
    "reports",
    "report_approvals",
    "native_journals",
    "native_statement_runs",
    "native_statement_approvals",
    "native_opening_evidence",
    "native_zero_opening_evidence",
    "period_accounting_drafts",
    "bot_posting_reviews",
    "native_book_report_runs",
    "journal_correction_drafts",
    "accounting_operations",
    "inventory_movements",
    "moadian_transmissions",
    "moadian_transmission_events",
    "operation_learning_events",
    "cheque_events",
    "cheque_clearances",
    "cash_scenarios",
    "report_builder_runs",
    "native_report_builder_runs",
    "native_invoice_builder_runs",
    "native_document_activities",
    "native_control_runs",
    "native_invoice_terms",
    "native_invoice_source_revisions",
    "native_invoice_allocations",
    "native_invoice_allocation_reversals",
    "native_invoice_snapshots",
    "native_forecast_runs",
    "native_bank_match_previews",
    "native_automation_previews",
    "native_automation_runs",
    "native_cash_scenarios",
    "control_activities",
    "automation_runs",
    "automation_previews",
    "group_match_decisions",
    "manual_group_previews",
    "account_import_previews",
    "dimension_allocations",
    "native_dimension_allocations",
    "native_dimension_report_runs",
    "operation_learning_corrections",
    "dimension_report_runs",
    "period_lock_events",
    "bot_extraction_proposals",
    "bot_extraction_reviews",
)


def resolve_immutable_tables() -> tuple[str, ...]:
    """Resolve all tables marked immutable either via registry mixin or canonical list."""
    names = set(IMMUTABLE)
    for mapper in Base.registry.mappers:
        cls = getattr(mapper, "class_", None)
        if cls and getattr(cls, "__immutable_fact__", False):
            if hasattr(mapper, "local_table") and mapper.local_table is not None:
                names.add(mapper.local_table.name)
    return tuple(sorted(names))


def obsolete_inventory_catalogue_guards(dialect: str) -> list[str]:
    tables = ("inventory_items", "inventory_warehouses")
    if dialect == "postgresql":
        return [f"DROP TRIGGER IF EXISTS immutable_fact ON {table}" for table in tables]
    return [
        f"DROP TRIGGER IF EXISTS immutable_{table}_{operation}"
        for table in tables
        for operation in ("UPDATE", "DELETE")
    ]


def postgres_security_statements() -> list[str]:
    statements = []
    for table in Base.metadata.sorted_tables:
        if "company_id" in table.c:
            name = table.name
            statements.extend(
                [
                    f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY",
                    f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY",
                    f"DROP POLICY IF EXISTS tenant_isolation ON {name}",
                    f"CREATE POLICY tenant_isolation ON {name} USING (company_id = current_setting('didban.company_id',true)) WITH CHECK (company_id = current_setting('didban.company_id',true))",
                ]
            )
    statements.extend(
        [
            "DROP POLICY IF EXISTS own_membership ON memberships",
            "CREATE POLICY own_membership ON memberships FOR SELECT USING (user_id = current_setting('didban.user_id',true))",
        ]
    )
    statements.append(
        "CREATE OR REPLACE FUNCTION deny_fact_change() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'immutable fact'; END $$"
    )
    for name in resolve_immutable_tables():
        statements.extend(
            [
                f"DROP TRIGGER IF EXISTS immutable_fact ON {name}",
                f"CREATE TRIGGER immutable_fact BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION deny_fact_change()",
            ]
        )
    statements.extend(obsolete_inventory_catalogue_guards("postgresql"))
    statements.extend(native_invoice_source_guards("postgresql"))
    return statements


def native_invoice_source_guards(dialect: str) -> list[str]:
    columns = ("id", "company_id", "operation_id", "direction", "source", "actor_id", "created_at")
    if dialect == "postgresql":
        changes = " OR ".join(
            f"NEW.{column}::jsonb IS DISTINCT FROM OLD.{column}::jsonb"
            if column == "source"
            else f"NEW.{column} IS DISTINCT FROM OLD.{column}"
            for column in columns
        )
        return [
            "CREATE OR REPLACE FUNCTION deny_native_invoice_source_change() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'immutable native invoice source'; END IF; "
            f"IF {changes} THEN RAISE EXCEPTION 'immutable native invoice source'; END IF; RETURN NEW; END $$",
            "DROP TRIGGER IF EXISTS immutable_native_invoice_source ON native_invoices",
            "CREATE TRIGGER immutable_native_invoice_source BEFORE UPDATE OR DELETE ON native_invoices FOR EACH ROW EXECUTE FUNCTION deny_native_invoice_source_change()",
        ]
    changes = " OR ".join(f"NEW.{column} IS NOT OLD.{column}" for column in columns)
    return [
        f"CREATE TRIGGER IF NOT EXISTS immutable_native_invoice_source_update BEFORE UPDATE ON native_invoices WHEN {changes} BEGIN SELECT RAISE(ABORT, 'immutable native invoice source'); END",
        "CREATE TRIGGER IF NOT EXISTS immutable_native_invoice_source_delete BEFORE DELETE ON native_invoices BEGIN SELECT RAISE(ABORT, 'immutable native invoice source'); END",
    ]


def _ensure_money_column(
    conn: Connection,
    dialect: str,
    table_name: str,
    column_name: str,
    default_value: str,
    *,
    nullable: bool,
) -> None:
    """Add or normalize a Money column to PostgreSQL NUMERIC(38, 6) or SQLite TEXT."""
    cols = {c["name"]: c for c in inspect(conn).get_columns(table_name)}
    null_sql = "" if nullable else " NOT NULL"
    if column_name not in cols:
        ddl = (
            f"NUMERIC(38, 6){null_sql} DEFAULT {default_value}"
            if dialect == "postgresql"
            else f"TEXT{null_sql} DEFAULT '{default_value}'"
        )
        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {ddl}"))
        return
    if dialect == "postgresql" and "NUMERIC" not in str(cols[column_name]["type"]).upper():
        conn.execute(text(f"ALTER TABLE {table_name} ALTER COLUMN {column_name} DROP DEFAULT"))
        expr = (
            f"NULLIF(TRIM({column_name}), '')::numeric(38, 6)"
            if nullable
            else f"COALESCE(NULLIF(TRIM({column_name}), ''), '{default_value}')::numeric(38, 6)"
        )
        conn.execute(
            text(f"ALTER TABLE {table_name} ALTER COLUMN {column_name} TYPE NUMERIC(38, 6) USING {expr}")
        )
        conn.execute(text(f"ALTER TABLE {table_name} ALTER COLUMN {column_name} SET DEFAULT {default_value}"))


def install_missing_money_constraints(connection: Connection) -> None:
    """Add and validate bounds on existing tables without rewriting financial data."""
    inspector = inspect(connection)
    for table in Base.metadata.sorted_tables:
        expected = [
            constraint
            for constraint in table.constraints
            if isinstance(constraint, CheckConstraint)
            and constraint.name
            and constraint.name.startswith("finite_")
        ]
        if not expected:
            continue
        installed = {item["name"] for item in inspector.get_check_constraints(table.name)}
        for constraint in sorted(expected, key=lambda item: item.name):
            if constraint.name not in installed:
                connection.execute(AddConstraint(constraint))
