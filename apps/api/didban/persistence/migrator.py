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
        f"GRANT SELECT, INSERT, UPDATE ON access_profiles TO {quoted}",
        f"GRANT SELECT, INSERT, DELETE ON membership_profiles TO {quoted}",
        f"REVOKE INSERT, UPDATE, DELETE ON permission_overrides FROM {quoted}",
        f"GRANT SELECT ON permission_overrides TO {quoted}",
        # The access audit trail is append-only for the application role.
        f"GRANT SELECT, INSERT ON access_audit_events, system_activity TO {quoted}",
        f"GRANT EXECUTE ON FUNCTION didban_user_companies(uuid) TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON company_settings TO {quoted}",
        # Settings snapshots are append-only for the application role.
        f"GRANT SELECT, INSERT ON company_settings_versions TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON branch_tax_units, branch_insurance_units TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON document_number_series TO {quoted}",
        f"GRANT SELECT, INSERT ON issued_document_numbers TO {quoted}",
        # Keep retired templates as installation evidence outside runtime access.
        f"REVOKE ALL ON document_templates FROM {quoted}",
        # The chart's template origin is fixed evidence once recorded.
        f"GRANT SELECT, INSERT ON company_charts TO {quoted}",
        # Accounts are deactivated, never deleted, by the application role.
        f"GRANT SELECT, INSERT, UPDATE ON chart_accounts TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON chart_account_roles TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_periods TO {quoted}",
        f"GRANT UPDATE (is_closed, version, updated_at) ON fiscal_periods TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_period_events, fiscal_carryforwards TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_close_cases, fiscal_close_case_events TO {quoted}",
        f"GRANT SELECT ON period_close_packages TO {quoted}",
        "GRANT INSERT (company_id, fiscal_year, version, period_version, request_key, digest, "
        f"snapshot, created_by) ON period_close_packages TO {quoted}",
        f"GRANT SELECT, INSERT ON period_close_package_journals, "
        f"period_close_package_approvals TO {quoted}",
        f"GRANT SELECT, INSERT ON assistant_threads, assistant_requests, "
        f"assistant_request_events TO {quoted}",
        f"GRANT SELECT, INSERT ON invoice_intake_sources, invoice_intake_versions TO {quoted}",
        f"GRANT SELECT, INSERT ON finance_automation_rules, finance_automation_runs TO {quoted}",
        f"GRANT UPDATE (enabled, version, first_run_at) ON finance_automation_rules TO {quoted}",
        f"GRANT SELECT, INSERT ON messenger_pairings TO {quoted}",
        f"GRANT UPDATE (chat_id, confirmed_at, revoked_at) ON messenger_pairings TO {quoted}",
        f"GRANT SELECT, INSERT ON report_deliveries TO {quoted}",
        f"GRANT UPDATE (revoked_at) ON report_deliveries TO {quoted}",
        f"GRANT SELECT, INSERT ON finance_work_cases, finance_work_events TO {quoted}",
        f"GRANT SELECT, INSERT ON customer_payment_promises TO {quoted}",
        f"GRANT SELECT, INSERT ON studio_reports, studio_report_versions, "
        f"studio_report_approvals TO {quoted}",
        f"GRANT UPDATE (archived_at, archived_by) ON studio_reports TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_months TO {quoted}",
        f"GRANT UPDATE (is_closed, version, updated_at) ON fiscal_months TO {quoted}",
        f"GRANT SELECT, INSERT ON fiscal_month_events TO {quoted}",
        f"GRANT SELECT, INSERT ON journal_range_locks, journal_range_reopens TO {quoted}",
        f"GRANT SELECT, INSERT ON company_currencies TO {quoted}",
        f"GRANT UPDATE (name, default_rate_source, version, updated_by, updated_at) "
        f"ON company_currencies TO {quoted}",
        f"REVOKE INSERT, UPDATE ON opening_balance_inputs FROM {quoted}",
        f"GRANT SELECT ON opening_balance_inputs TO {quoted}",
        f"GRANT SELECT, INSERT ON master_data_records, counterparty_commercial_profiles, "
        f"measurement_units TO {quoted}",
        f"GRANT UPDATE (base_quantity) ON measurement_units TO {quoted}",
        f"GRANT UPDATE (code, name, branch_id, unit, secondary_unit, tax_item_id, vat_percent, "
        f"is_active, version, updated_by, updated_at) "
        f"ON master_data_records TO {quoted}",
        f"GRANT SELECT, INSERT ON trade_orders, trade_order_lines TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_order_approvals, sales_order_confirmations TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_shipments, purchase_shipment_events TO {quoted}",
        f"GRANT SELECT, INSERT ON fixed_asset_impairments, fixed_asset_production TO {quoted}",
        f"GRANT SELECT, INSERT ON employee_loans, employee_loan_events TO {quoted}",
        f"GRANT UPDATE (version) ON purchase_shipments TO {quoted}",
        f"GRANT SELECT, INSERT ON vat_rule_versions, vat_rule_approvals, "
        f"fiscal_invoice_comparisons TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_budgets, purchase_budget_versions, "
        f"purchase_budget_approvals, purchase_budget_order_decisions TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_requisitions TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_supplier_quotes TO {quoted}",
        f"GRANT SELECT, INSERT ON sales_quotes, sales_quote_conversions TO {quoted}",
        f"GRANT UPDATE (status, version, reviewed_by, reviewed_at, resolution_digest, "
        f"dismissal_reason, purchase_order_id, selected_quote_id, quote_comparison_digest, "
        f"quote_selection_reason) ON purchase_requisitions TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON trade_documents, trade_document_lines, "
        f"trade_document_matches TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_invoice_withdrawals TO {quoted}",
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
        f"settlement_allocations, opening_invoices TO {quoted}",
        f"GRANT SELECT ON settlement_allocation_timeline TO {quoted}",
        f"GRANT SELECT ON fx_invoice_carrying_timeline, sales_billed_deliveries TO {quoted}",
        f"GRANT SELECT ON foreign_return_credit_timeline TO {quoted}",
        f"GRANT SELECT, INSERT ON sales_commission_terms, sales_commission_postings TO {quoted}",
        f"GRANT SELECT, INSERT ON fx_invoice_revaluations TO {quoted}",
        f"GRANT SELECT, INSERT ON advance_applications TO {quoted}",
        f"GRANT SELECT ON posted_advance_applications TO {quoted}",
        # Bank statement intake and reconciliation are append-only.
        f"GRANT SELECT, INSERT ON bank_statement_lines, reconciliation_matches, "
        f"reconciliation_match_reversals, reconciliation_explanations TO {quoted}",
        f"GRANT SELECT ON active_reconciliation_matches TO {quoted}",
        f"GRANT UPDATE (status) ON bank_statement_lines TO {quoted}",
        # D20 rates are immutable evidence; confirmations are append-only.
        f"GRANT SELECT, INSERT ON currency_rates, currency_rate_confirmations TO {quoted}",
        f"GRANT SELECT, INSERT ON treasury_transfers, treasury_postings, "
        f"treasury_transfer_reversals TO {quoted}",
        f"GRANT SELECT, INSERT ON treasury_documents, treasury_channels, "
        f"treasury_channel_receipts, treasury_channel_receipt_voids, "
        f"treasury_payout_allocations TO {quoted}",
        f"GRANT SELECT ON effective_treasury_payout_allocations TO {quoted}",
        f"GRANT SELECT, INSERT ON treasury_checkbooks, treasury_checks, "
        f"treasury_check_cancellations TO {quoted}",
        f"GRANT SELECT, INSERT ON treasury_commitments, treasury_loan_installments TO {quoted}",
        f"GRANT SELECT, INSERT ON cash_balance_verifications, cash_forecast_snapshots, "
        f"operating_cash_floor_versions TO {quoted}",
        f"GRANT SELECT, INSERT ON employment_agreement_versions, payroll_attendance_versions, "
        f"payroll_monthly_work_versions, payroll_slips, payroll_payments TO {quoted}",
        f"GRANT SELECT, INSERT ON payroll_annual_rules, payroll_benefit_approvals TO {quoted}",
        f"GRANT SELECT, INSERT ON payroll_deduction_lists, payroll_deduction_list_approvals "
        f"TO {quoted}",
        f"GRANT SELECT, INSERT ON fixed_asset_categories, fixed_assets, fixed_asset_services, "
        f"fixed_asset_purchase_units, "
        f"fixed_asset_depreciations, fixed_asset_retirements, fixed_asset_custody TO {quoted}",
        "GRANT UPDATE (retired_on, reason, evidence, proceeds_irr, instrument_kind, instrument_id) "
        f"ON fixed_asset_retirements TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_cost_documents, purchase_cost_lines TO {quoted}",
        f"GRANT SELECT, INSERT ON inventory_item_profiles, inventory_unit_conversions, "
        f"inventory_lots, inventory_movements, inventory_cost_layers, "
        f"inventory_layer_consumptions, inventory_adjustment_consumptions, "
        f"inventory_landed_cost_consumptions, inventory_carried_landed_costs, "
        f"inventory_valuation_allowances TO {quoted}",
        f"GRANT UPDATE (weight_per_base_unit) ON inventory_item_profiles TO {quoted}",
        f"GRANT SELECT, INSERT, DELETE ON inventory_item_barcodes TO {quoted}",
        f"GRANT SELECT, INSERT ON inventory_posting_counters TO {quoted}",
        f"GRANT UPDATE (last_sequence) ON inventory_posting_counters TO {quoted}",
        f"GRANT SELECT, INSERT ON inventory_layer_adjustments TO {quoted}",
        f"GRANT UPDATE (remaining_share_irr, consumed_share_irr) "
        f"ON inventory_layer_adjustments TO {quoted}",
        f"GRANT SELECT, INSERT ON inventory_reservations TO {quoted}",
        f"GRANT UPDATE (consumed_quantity, status, version, updated_at) "
        f"ON inventory_reservations TO {quoted}",
        f"GRANT SELECT, INSERT ON inventory_stock_balances TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON "
        f"inventory_adjustments, inventory_valuation_actions, settlement_adjustments "
        f"TO {quoted}",
        f"REVOKE UPDATE ON trade_returns FROM {quoted}",
        f"GRANT SELECT, INSERT ON trade_returns, sales_return_postings TO {quoted}",
        f"GRANT SELECT, INSERT ON purchase_return_postings TO {quoted}",
        f"GRANT UPDATE (status, version, posted_by, posted_at) ON trade_returns TO {quoted}",
        f"REVOKE UPDATE ON inventory_stocktakes FROM {quoted}",
        f"GRANT SELECT, INSERT ON inventory_stocktakes TO {quoted}",
        f"GRANT UPDATE (status, version, posted_by, posted_at) ON inventory_stocktakes TO {quoted}",
        f"GRANT SELECT, INSERT ON trade_return_lines, inventory_stocktake_lines, "
        f"inventory_lot_serials, inventory_consignments, commercial_contracts, "
        f"commercial_price_rules, replenishment_suggestions "
        f"TO {quoted}",
        f"REVOKE INSERT ON commercial_credit_limits FROM {quoted}",
        f"GRANT SELECT ON commercial_credit_limits TO {quoted}",
        f"GRANT SELECT, INSERT ON inventory_replenishment_policies TO {quoted}",
        f"GRANT UPDATE (minimum_quantity, maximum_quantity, lead_time_days, enabled, version, "
        f"updated_by, updated_at) ON inventory_replenishment_policies TO {quoted}",
        f"GRANT UPDATE (quantity, value_irr, last_posting_sequence, updated_at) "
        f"ON inventory_stock_balances TO {quoted}",
        f"GRANT SELECT, INSERT ON workbook_imports, workbook_import_versions TO {quoted}",
        f"GRANT UPDATE (current_version, confirmed_at) ON workbook_imports TO {quoted}",
        f"GRANT SELECT, INSERT ON provider_requests, provider_request_events TO {quoted}",
        f"GRANT UPDATE (current_version) ON provider_requests TO {quoted}",
    ]
    for statement in statements:
        conn.exec_driver_sql(statement)
