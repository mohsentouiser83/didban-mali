"""Versioned incremental schema migration registry and forward-only recovery metadata."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

MIGRATION_TABLE_DDL = (
    "CREATE TABLE IF NOT EXISTS didban_schema_migrations ("
    "version INTEGER PRIMARY KEY, "
    "name VARCHAR(120) NOT NULL, "
    "checksum VARCHAR(64) NOT NULL, "
    "irreversible INTEGER NOT NULL DEFAULT 1, "
    "applied_at VARCHAR(40) NOT NULL"
    ")"
)


@dataclass(frozen=True, slots=True)
class MigrationStep:
    version: int
    name: str
    irreversible: bool
    description: str
    recovery_note: str

    @property
    def checksum(self) -> str:
        raw = f"{self.version}:{self.name}:{int(self.irreversible)}:{self.description}"
        return sha256(raw.encode("utf-8")).hexdigest()


MIGRATIONS: tuple[MigrationStep, ...] = (
    MigrationStep(
        version=1,
        name="baseline_core_and_tenants",
        irreversible=True,
        description="Initial installation, companies, memberships, processing, and native book tables",
        recovery_note="Restore from pre-install database backup; do not drop financial tables.",
    ),
    MigrationStep(
        version=2,
        name="commercial_and_proforma_extensions",
        irreversible=True,
        description="Proforma invoice discounts, employee contract weekly hours, and counterparty types",
        recovery_note="Restore pre-upgrade snapshot; additive columns preserve historical rows.",
    ),
    MigrationStep(
        version=3,
        name="four_level_account_hierarchy_and_module_access",
        irreversible=True,
        description="Account hierarchy levels, module_access JSON, and treasury POS/chequebook links",
        recovery_note="Restore pre-upgrade snapshot; hierarchy backfill is non-destructive.",
    ),
    MigrationStep(
        version=4,
        name="inventory_units_and_catalogue_links",
        irreversible=True,
        description="Inventory base/secondary units and warehouse-item links",
        recovery_note="Restore pre-upgrade snapshot; unit additions are additive.",
    ),
    MigrationStep(
        version=5,
        name="commercial_multiline_d24_d35_and_vat",
        irreversible=True,
        description="Multi-line commercial documents, returns, quarantine, credits, VAT, and net-before-discount",
        recovery_note="Restore pre-upgrade snapshot; financial line columns are immutable once posted.",
    ),
    MigrationStep(
        version=6,
        name="draft_document_numbers_and_payroll_permissions",
        irreversible=True,
        description="Accounting draft reference/document numbers and view_payroll permission",
        recovery_note="Restore pre-upgrade snapshot; additive columns only.",
    ),
    MigrationStep(
        version=7,
        name="inventory_unit_hierarchy_and_commercial_additions",
        irreversible=True,
        description="InventoryUnit parent_id hierarchy and commercial document additions",
        recovery_note="Restore pre-upgrade snapshot; additive columns only.",
    ),
    MigrationStep(
        version=8,
        name="add_schema_migrations_registry",
        irreversible=True,
        description="Track applied incremental schema versions in didban_schema_migrations",
        recovery_note="Registry table is metadata-only; restore pre-upgrade snapshot if reverting.",
    ),
    MigrationStep(
        version=9,
        name="payroll_rate_sets_and_run_snapshots",
        irreversible=True,
        description="Versioned payroll_rate_sets table, manage_payroll_rates permission, and payroll_runs rate references",
        recovery_note="Restore pre-upgrade snapshot; seeded rate sets start in draft status.",
    ),
    MigrationStep(
        version=10,
        name="analysis_insights",
        irreversible=True,
        description="Immutable derived analysis_insights linked to native statement and forecast runs",
        recovery_note="Derived table only; restore pre-upgrade snapshot or regenerate from frozen sources.",
    ),
    MigrationStep(
        version=12,
        name="company_custom_roles",
        irreversible=True,
        description="Versioned company-scoped custom roles and membership role assignments",
        recovery_note="Additive role table and nullable membership reference preserve existing fixed roles.",
    ),
    MigrationStep(
        version=13,
        name="template_free_import_pipeline",
        irreversible=True,
        description="Versioned Excel/CSV import sessions, profiles, interpretations, validation, questions, confirmations and row evidence",
        recovery_note="Import metadata and evidence are additive; restore a pre-upgrade snapshot before reverting. Original source files remain preserved.",
    ),
    MigrationStep(
        version=14,
        name="employee_loans_and_installments",
        irreversible=True,
        description="Employee loans/salary advances and monthly installments reserved by payroll slips and deducted on posting",
        recovery_note="Additive tables only; restore a pre-upgrade snapshot before reverting. Posted payroll journals are unaffected.",
    ),
    MigrationStep(
        version=15,
        name="payroll_slip_arrears",
        irreversible=True,
        description="Retroactive salary arrears amount and per-month evidence on payroll slips",
        recovery_note="Additive columns only; restore a pre-upgrade snapshot before reverting.",
    ),
)


def list_applied_versions(conn: Connection) -> set[int]:
    inspector = inspect(conn)
    if not inspector.has_table("didban_schema_migrations"):
        return set()
    rows = conn.execute(text("SELECT version FROM didban_schema_migrations")).scalars().all()
    return {int(v) for v in rows}


def list_pending_migrations(conn: Connection, target_version: int) -> list[MigrationStep]:
    applied = list_applied_versions(conn)
    return [step for step in MIGRATIONS if step.version <= target_version and step.version not in applied]


def record_applied_migrations(conn: Connection, target_version: int) -> list[int]:
    conn.execute(text(MIGRATION_TABLE_DDL))
    applied = list_applied_versions(conn)
    recorded: list[int] = []
    stamp = datetime.now(timezone.utc).isoformat()
    for step in MIGRATIONS:
        if step.version > target_version or step.version in applied:
            continue
        conn.execute(
            text(
                "INSERT INTO didban_schema_migrations (version, name, checksum, irreversible, applied_at) "
                "VALUES (:version, :name, :checksum, :irreversible, :applied_at)"
            ),
            {
                "version": step.version,
                "name": step.name,
                "checksum": step.checksum,
                "irreversible": 1 if step.irreversible else 0,
                "applied_at": stamp,
            },
        )
        recorded.append(step.version)
    return recorded


def verify_migrations_applied(conn: Connection, target_version: int) -> None:
    pending = list_pending_migrations(conn, target_version)
    if pending:
        names = ", ".join(f"v{step.version}:{step.name}" for step in pending)
        raise RuntimeError(
            f"Pending schema migrations detected ({names}). Run python -m didban.migrate before starting."
        )
