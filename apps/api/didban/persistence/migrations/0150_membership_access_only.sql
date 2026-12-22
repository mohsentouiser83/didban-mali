-- Preserve the prior role in the audit before retiring the membership column.
DROP TRIGGER permission_overrides_payroll_guard ON permission_overrides;
DROP TRIGGER memberships_viewer_payroll_guard ON memberships;
DROP FUNCTION didban_check_payroll_override();
DROP FUNCTION didban_check_viewer_role();

-- Preserve the exact effective grants for memberships whose legacy restrictions
-- or individual overrides would otherwise change their access.
DO $$
DECLARE
    company_row record;
    member_row record;
    assigned_id varchar(40);
    grants jsonb;
    previous_ids jsonb;
BEGIN
    FOR company_row IN SELECT id FROM companies LOOP
        PERFORM set_config('didban.company_id', company_row.id::text, true);
        FOR member_row IN SELECT m.*, u.display_name FROM memberships m
            JOIN users u ON u.id = m.user_id WHERE m.company_id = company_row.id
        LOOP
            INSERT INTO access_audit_events (id, company_id, subject_user_id, event, detail)
            VALUES (gen_random_uuid(), company_row.id, member_row.user_id, 'member.organizational_role_retired',
                    jsonb_build_object('legacy_role', member_row.role, 'membership_id', member_row.id));
            IF member_row.profiles_configured AND (member_row.role IS DISTINCT FROM 'viewer' OR NOT EXISTS (
                SELECT 1 FROM membership_profiles mp JOIN access_profiles p
                    ON p.company_id = mp.company_id AND p.id = mp.profile_id
                    CROSS JOIN LATERAL jsonb_array_elements(p.permissions) entry
                WHERE mp.membership_id = member_row.id AND entry->>0 IN ('payroll', 'employees', 'employment_agreements', 'attendance', 'payslips', 'payroll_payments', 'employee_loans', 'payroll_remittances', 'insurance_lists', 'payroll_tax_lists')
            )) THEN
                CONTINUE;
            END IF;
            WITH mapping(parent, legacy_action, entity, action) AS (VALUES
                    ('members', 'export', 'access_audit', 'export'),
                    ('members', 'view', 'access_audit', 'view'),
                    ('members', 'create', 'access_profiles', 'create'),
                    ('members', 'edit', 'access_profiles', 'edit'),
                    ('members', 'export', 'access_profiles', 'export'),
                    ('members', 'view', 'access_profiles', 'view'),
                    ('chart_of_accounts', 'edit', 'account_roles', 'edit'),
                    ('chart_of_accounts', 'view', 'account_roles', 'view'),
                    ('settlements', 'approve', 'advance_applications', 'approve'),
                    ('settlements', 'create', 'advance_applications', 'create'),
                    ('settlements', 'view', 'advance_applications', 'view'),
                    ('fixed_assets', 'create', 'asset_categories', 'create'),
                    ('fixed_assets', 'view', 'asset_categories', 'view'),
                    ('fixed_assets', 'edit', 'asset_custody', 'edit'),
                    ('fixed_assets', 'view', 'asset_custody', 'view'),
                    ('fixed_assets', 'approve', 'asset_depreciation', 'approve'),
                    ('fixed_assets', 'create', 'asset_depreciation', 'create'),
                    ('fixed_assets', 'view', 'asset_depreciation', 'view'),
                    ('fixed_assets', 'approve', 'asset_impairment', 'approve'),
                    ('fixed_assets', 'create', 'asset_impairment', 'create'),
                    ('fixed_assets', 'view', 'asset_impairment', 'view'),
                    ('fixed_assets', 'view', 'asset_reconciliation', 'view'),
                    ('fixed_assets', 'create', 'asset_register', 'create'),
                    ('fixed_assets', 'edit', 'asset_register', 'edit'),
                    ('fixed_assets', 'view', 'asset_register', 'view'),
                    ('fixed_assets', 'approve', 'asset_retirement', 'approve'),
                    ('fixed_assets', 'create', 'asset_retirement', 'create'),
                    ('fixed_assets', 'edit', 'asset_retirement', 'edit'),
                    ('fixed_assets', 'view', 'asset_retirement', 'view'),
                    ('payroll', 'create', 'attendance', 'create'),
                    ('payroll', 'edit', 'attendance', 'edit'),
                    ('payroll', 'export', 'attendance', 'export'),
                    ('payroll', 'import', 'attendance', 'import'),
                    ('payroll', 'view', 'attendance', 'view'),
                    ('reconciliation', 'approve', 'bank_reconciliation', 'approve'),
                    ('reconciliation', 'edit', 'bank_reconciliation', 'edit'),
                    ('reconciliation', 'export', 'bank_reconciliation', 'export'),
                    ('reconciliation', 'view', 'bank_reconciliation', 'view'),
                    ('reconciliation', 'create', 'bank_statement_lines', 'create'),
                    ('reconciliation', 'export', 'bank_statement_lines', 'export'),
                    ('reconciliation', 'import', 'bank_statement_lines', 'import'),
                    ('reconciliation', 'view', 'bank_statement_lines', 'view'),
                    ('treasury', 'view', 'cash_activity', 'view'),
                    ('treasury', 'approve', 'cash_balances', 'approve'),
                    ('treasury', 'view', 'cash_balances', 'view'),
                    ('treasury', 'create', 'cash_forecasts', 'create'),
                    ('treasury', 'view', 'cash_forecasts', 'view'),
                    ('treasury', 'approve', 'channel_receipts', 'approve'),
                    ('treasury', 'create', 'channel_receipts', 'create'),
                    ('treasury', 'view', 'channel_receipts', 'view'),
                    ('treasury', 'create', 'checkbooks', 'create'),
                    ('treasury', 'export', 'checkbooks', 'export'),
                    ('treasury', 'view', 'checkbooks', 'view'),
                    ('treasury', 'approve', 'checks', 'approve'),
                    ('treasury', 'create', 'checks', 'create'),
                    ('treasury', 'export', 'checks', 'export'),
                    ('treasury', 'import', 'checks', 'import'),
                    ('treasury', 'view', 'checks', 'view'),
                    ('reports', 'approve', 'close_packages', 'approve'),
                    ('reports', 'create', 'close_packages', 'create'),
                    ('reports', 'export', 'close_packages', 'export'),
                    ('reports', 'view', 'close_packages', 'view'),
                    ('reports', 'create', 'collection_review', 'create'),
                    ('reports', 'view', 'collection_review', 'view'),
                    ('sales', 'create', 'commercial_contracts', 'create'),
                    ('sales', 'view', 'commercial_contracts', 'view'),
                    ('counterparties', 'edit', 'commercial_profiles', 'edit'),
                    ('counterparties', 'view', 'commercial_profiles', 'view'),
                    ('inventory', 'approve', 'consignments', 'approve'),
                    ('inventory', 'create', 'consignments', 'create'),
                    ('inventory', 'view', 'consignments', 'view'),
                    ('dimensions', 'create', 'cost_centers', 'create'),
                    ('dimensions', 'delete', 'cost_centers', 'delete'),
                    ('dimensions', 'edit', 'cost_centers', 'edit'),
                    ('dimensions', 'export', 'cost_centers', 'export'),
                    ('dimensions', 'import', 'cost_centers', 'import'),
                    ('dimensions', 'view', 'cost_centers', 'view'),
                    ('reconciliation', 'view', 'counterparty_reconciliation', 'view'),
                    ('company_settings', 'edit', 'currencies', 'edit'),
                    ('company_settings', 'export', 'currencies', 'export'),
                    ('company_settings', 'view', 'currencies', 'view'),
                    ('sales', 'approve', 'customer_credit', 'approve'),
                    ('sales', 'view', 'customer_credit', 'view'),
                    ('settlements', 'approve', 'customer_receipts', 'approve'),
                    ('settlements', 'create', 'customer_receipts', 'create'),
                    ('settlements', 'export', 'customer_receipts', 'export'),
                    ('settlements', 'import', 'customer_receipts', 'import'),
                    ('settlements', 'view', 'customer_receipts', 'view'),
                    ('reports', 'view', 'data_readiness', 'view'),
                    ('reports', 'view', 'delivery_margin', 'view'),
                    ('reports', 'view', 'discount_scenarios', 'view'),
                    ('company_settings', 'edit', 'document_numbering', 'edit'),
                    ('company_settings', 'export', 'document_numbering', 'export'),
                    ('company_settings', 'view', 'document_numbering', 'view'),
                    ('company_settings', 'edit', 'document_templates', 'edit'),
                    ('company_settings', 'export', 'document_templates', 'export'),
                    ('company_settings', 'view', 'document_templates', 'view'),
                    ('payroll', 'approve', 'employee_loans', 'approve'),
                    ('payroll', 'create', 'employee_loans', 'create'),
                    ('payroll', 'post', 'employee_loans', 'post'),
                    ('payroll', 'view', 'employee_loans', 'view'),
                    ('payroll', 'create', 'employees', 'create'),
                    ('payroll', 'delete', 'employees', 'delete'),
                    ('payroll', 'edit', 'employees', 'edit'),
                    ('payroll', 'export', 'employees', 'export'),
                    ('payroll', 'import', 'employees', 'import'),
                    ('payroll', 'view', 'employees', 'view'),
                    ('payroll', 'create', 'employment_agreements', 'create'),
                    ('payroll', 'edit', 'employment_agreements', 'edit'),
                    ('payroll', 'export', 'employment_agreements', 'export'),
                    ('payroll', 'import', 'employment_agreements', 'import'),
                    ('payroll', 'view', 'employment_agreements', 'view'),
                    ('company_settings', 'edit', 'exchange_rates', 'edit'),
                    ('company_settings', 'view', 'exchange_rates', 'view'),
                    ('reports', 'create', 'finance_automation', 'create'),
                    ('reports', 'edit', 'finance_automation', 'edit'),
                    ('reports', 'view', 'finance_automation', 'view'),
                    ('reports', 'create', 'finance_work_cases', 'create'),
                    ('reports', 'edit', 'finance_work_cases', 'edit'),
                    ('reports', 'view', 'finance_work_cases', 'view'),
                    ('reports', 'view', 'financial_explanations', 'view'),
                    ('reconciliation', 'approve', 'fiscal_close_cases', 'approve'),
                    ('reconciliation', 'create', 'fiscal_close_cases', 'create'),
                    ('reconciliation', 'edit', 'fiscal_close_cases', 'edit'),
                    ('reconciliation', 'view', 'fiscal_close_cases', 'view'),
                    ('tax', 'approve', 'fiscal_comparisons', 'approve'),
                    ('tax', 'import', 'fiscal_comparisons', 'import'),
                    ('tax', 'view', 'fiscal_comparisons', 'view'),
                    ('reports', 'view', 'idle_stock', 'view'),
                    ('treasury', 'approve', 'instrument_revaluation', 'approve'),
                    ('treasury', 'create', 'instrument_revaluation', 'create'),
                    ('treasury', 'view', 'instrument_revaluation', 'view'),
                    ('payroll', 'approve', 'insurance_lists', 'approve'),
                    ('payroll', 'create', 'insurance_lists', 'create'),
                    ('payroll', 'export', 'insurance_lists', 'export'),
                    ('payroll', 'view', 'insurance_lists', 'view'),
                    ('inventory', 'create', 'inventory_profiles', 'create'),
                    ('inventory', 'edit', 'inventory_profiles', 'edit'),
                    ('inventory', 'view', 'inventory_profiles', 'view'),
                    ('reconciliation', 'view', 'inventory_reconciliation', 'view'),
                    ('treasury', 'approve', 'invoice_revaluation', 'approve'),
                    ('treasury', 'create', 'invoice_revaluation', 'create'),
                    ('treasury', 'view', 'invoice_revaluation', 'view'),
                    ('inventory', 'create', 'item_barcodes', 'create'),
                    ('inventory', 'view', 'item_barcodes', 'view'),
                    ('inventory', 'create', 'item_units', 'create'),
                    ('inventory', 'view', 'item_units', 'view'),
                    ('periods', 'approve', 'journal_range_locks', 'approve'),
                    ('periods', 'create', 'journal_range_locks', 'create'),
                    ('periods', 'view', 'journal_range_locks', 'view'),
                    ('inventory', 'approve', 'linked_purchase_costs', 'approve'),
                    ('inventory', 'create', 'linked_purchase_costs', 'create'),
                    ('inventory', 'view', 'linked_purchase_costs', 'view'),
                    ('treasury', 'edit', 'liquidity_floor', 'edit'),
                    ('treasury', 'view', 'liquidity_floor', 'view'),
                    ('company_settings', 'view', 'model_usage', 'view'),
                    ('journals', 'create', 'opening_balances', 'create'),
                    ('journals', 'import', 'opening_balances', 'import'),
                    ('journals', 'view', 'opening_balances', 'view'),
                    ('inventory', 'approve', 'opening_inventory', 'approve'),
                    ('inventory', 'import', 'opening_inventory', 'import'),
                    ('inventory', 'view', 'opening_inventory', 'view'),
                    ('settlements', 'import', 'opening_invoices', 'import'),
                    ('settlements', 'view', 'opening_invoices', 'view'),
                    ('settlements', 'export', 'payables', 'export'),
                    ('settlements', 'view', 'payables', 'view'),
                    ('treasury', 'create', 'payment_channels', 'create'),
                    ('treasury', 'view', 'payment_channels', 'view'),
                    ('settlements', 'edit', 'payment_promises', 'edit'),
                    ('settlements', 'view', 'payment_promises', 'view'),
                    ('reconciliation', 'view', 'payout_reconciliation', 'view'),
                    ('payroll', 'approve', 'payroll_payments', 'approve'),
                    ('payroll', 'create', 'payroll_payments', 'create'),
                    ('payroll', 'edit', 'payroll_payments', 'edit'),
                    ('payroll', 'export', 'payroll_payments', 'export'),
                    ('payroll', 'post', 'payroll_payments', 'post'),
                    ('payroll', 'view', 'payroll_payments', 'view'),
                    ('payroll', 'approve', 'payroll_remittances', 'approve'),
                    ('payroll', 'create', 'payroll_remittances', 'create'),
                    ('payroll', 'post', 'payroll_remittances', 'post'),
                    ('payroll', 'view', 'payroll_remittances', 'view'),
                    ('payroll', 'approve', 'payroll_tax_lists', 'approve'),
                    ('payroll', 'create', 'payroll_tax_lists', 'create'),
                    ('payroll', 'export', 'payroll_tax_lists', 'export'),
                    ('payroll', 'view', 'payroll_tax_lists', 'view'),
                    ('payroll', 'approve', 'payslips', 'approve'),
                    ('payroll', 'create', 'payslips', 'create'),
                    ('payroll', 'post', 'payslips', 'post'),
                    ('payroll', 'view', 'payslips', 'view'),
                    ('journals', 'create', 'period_adjustments', 'create'),
                    ('journals', 'edit', 'period_adjustments', 'edit'),
                    ('journals', 'view', 'period_adjustments', 'view'),
                    ('sales', 'create', 'price_rules', 'create'),
                    ('sales', 'view', 'price_rules', 'view'),
                    ('reports', 'view', 'profitability', 'view'),
                    ('dimensions', 'create', 'projects', 'create'),
                    ('dimensions', 'delete', 'projects', 'delete'),
                    ('dimensions', 'edit', 'projects', 'edit'),
                    ('dimensions', 'export', 'projects', 'export'),
                    ('dimensions', 'import', 'projects', 'import'),
                    ('dimensions', 'view', 'projects', 'view'),
                    ('inventory', 'approve', 'purchase_costs', 'approve'),
                    ('inventory', 'create', 'purchase_costs', 'create'),
                    ('inventory', 'view', 'purchase_costs', 'export'),
                    ('inventory', 'view', 'purchase_costs', 'view'),
                    ('purchasing', 'approve', 'purchase_invoices', 'approve'),
                    ('purchasing', 'create', 'purchase_invoices', 'create'),
                    ('purchasing', 'view', 'purchase_invoices', 'export'),
                    ('purchasing', 'import', 'purchase_invoices', 'import'),
                    ('purchasing', 'view', 'purchase_invoices', 'view'),
                    ('purchasing', 'approve', 'purchase_orders', 'approve'),
                    ('purchasing', 'create', 'purchase_orders', 'create'),
                    ('purchasing', 'view', 'purchase_orders', 'export'),
                    ('purchasing', 'import', 'purchase_orders', 'import'),
                    ('purchasing', 'view', 'purchase_orders', 'view'),
                    ('purchasing', 'approve', 'purchase_requisitions', 'approve'),
                    ('purchasing', 'create', 'purchase_requisitions', 'create'),
                    ('purchasing', 'view', 'purchase_requisitions', 'view'),
                    ('purchasing', 'approve', 'purchase_returns', 'approve'),
                    ('purchasing', 'create', 'purchase_returns', 'create'),
                    ('purchasing', 'view', 'purchase_returns', 'export'),
                    ('purchasing', 'view', 'purchase_returns', 'view'),
                    ('purchasing', 'create', 'purchase_shipments', 'create'),
                    ('purchasing', 'view', 'purchase_shipments', 'view'),
                    ('inventory', 'approve', 'purchase_transit', 'approve'),
                    ('inventory', 'create', 'purchase_transit', 'create'),
                    ('inventory', 'view', 'purchase_transit', 'view'),
                    ('purchasing', 'view', 'purchase_workflow', 'view'),
                    ('settlements', 'export', 'receivables', 'export'),
                    ('settlements', 'view', 'receivables', 'view'),
                    ('inventory', 'edit', 'replenishment', 'edit'),
                    ('inventory', 'import', 'replenishment', 'import'),
                    ('inventory', 'view', 'replenishment', 'view'),
                    ('reports', 'view', 'replenishment_analysis', 'view'),
                    ('reports', 'create', 'report_deliveries', 'create'),
                    ('reports', 'edit', 'report_deliveries', 'edit'),
                    ('reports', 'export', 'report_deliveries', 'export'),
                    ('reports', 'view', 'report_deliveries', 'view'),
                    ('reports', 'approve', 'report_studio', 'approve'),
                    ('reports', 'create', 'report_studio', 'create'),
                    ('reports', 'delete', 'report_studio', 'delete'),
                    ('reports', 'edit', 'report_studio', 'edit'),
                    ('reports', 'export', 'report_studio', 'export'),
                    ('reports', 'view', 'report_studio', 'view'),
                    ('dimensions', 'create', 'sales_channels', 'create'),
                    ('dimensions', 'delete', 'sales_channels', 'delete'),
                    ('dimensions', 'edit', 'sales_channels', 'edit'),
                    ('dimensions', 'export', 'sales_channels', 'export'),
                    ('dimensions', 'import', 'sales_channels', 'import'),
                    ('dimensions', 'view', 'sales_channels', 'view'),
                    ('sales', 'approve_commission', 'sales_commissions', 'approve_commission'),
                    ('sales', 'create', 'sales_commissions', 'create'),
                    ('sales', 'view', 'sales_commissions', 'view'),
                    ('sales', 'approve', 'sales_invoices', 'approve'),
                    ('sales', 'approve_discount', 'sales_invoices', 'approve_discount'),
                    ('sales', 'create', 'sales_invoices', 'create'),
                    ('sales', 'view', 'sales_invoices', 'export'),
                    ('sales', 'import', 'sales_invoices', 'import'),
                    ('sales', 'view', 'sales_invoices', 'view'),
                    ('sales', 'approve', 'sales_orders', 'approve'),
                    ('sales', 'create', 'sales_orders', 'create'),
                    ('sales', 'view', 'sales_orders', 'export'),
                    ('sales', 'import', 'sales_orders', 'import'),
                    ('sales', 'view', 'sales_orders', 'view'),
                    ('sales', 'approve', 'sales_quotes', 'approve'),
                    ('sales', 'create', 'sales_quotes', 'create'),
                    ('sales', 'view', 'sales_quotes', 'view'),
                    ('sales', 'approve', 'sales_returns', 'approve'),
                    ('sales', 'create', 'sales_returns', 'create'),
                    ('sales', 'view', 'sales_returns', 'export'),
                    ('sales', 'view', 'sales_returns', 'view'),
                    ('purchasing', 'approve', 'service_purchase_invoices', 'approve'),
                    ('purchasing', 'create', 'service_purchase_invoices', 'create'),
                    ('purchasing', 'view', 'service_purchase_invoices', 'export'),
                    ('purchasing', 'import', 'service_purchase_invoices', 'import'),
                    ('purchasing', 'view', 'service_purchase_invoices', 'view'),
                    ('settlements', 'approve', 'settlement_adjustments', 'approve'),
                    ('settlements', 'create', 'settlement_adjustments', 'create'),
                    ('settlements', 'view', 'settlement_adjustments', 'view'),
                    ('reports', 'export', 'standard_reports', 'export'),
                    ('reports', 'view', 'standard_reports', 'view'),
                    ('inventory', 'approve', 'stock_allowances', 'approve'),
                    ('inventory', 'create', 'stock_allowances', 'create'),
                    ('inventory', 'view', 'stock_allowances', 'view'),
                    ('inventory', 'view', 'stock_balances', 'export'),
                    ('inventory', 'view', 'stock_balances', 'view'),
                    ('inventory', 'approve', 'stock_dispatches', 'approve'),
                    ('inventory', 'create', 'stock_dispatches', 'create'),
                    ('inventory', 'view', 'stock_dispatches', 'export'),
                    ('inventory', 'view', 'stock_dispatches', 'view'),
                    ('inventory', 'view', 'stock_documents', 'export'),
                    ('inventory', 'view', 'stock_documents', 'view'),
                    ('inventory', 'create', 'stock_lots', 'create'),
                    ('inventory', 'edit', 'stock_lots', 'edit'),
                    ('inventory', 'view', 'stock_lots', 'view'),
                    ('inventory', 'view', 'stock_monitoring', 'export'),
                    ('inventory', 'view', 'stock_monitoring', 'view'),
                    ('inventory', 'approve', 'stock_promotions', 'approve'),
                    ('inventory', 'create', 'stock_promotions', 'create'),
                    ('inventory', 'view', 'stock_promotions', 'view'),
                    ('inventory', 'create', 'stock_quality', 'create'),
                    ('inventory', 'edit', 'stock_quality', 'edit'),
                    ('inventory', 'view', 'stock_quality', 'view'),
                    ('inventory', 'approve', 'stock_receipts', 'approve'),
                    ('inventory', 'create', 'stock_receipts', 'create'),
                    ('inventory', 'view', 'stock_receipts', 'export'),
                    ('inventory', 'view', 'stock_receipts', 'view'),
                    ('inventory', 'create', 'stock_reservations', 'create'),
                    ('inventory', 'edit', 'stock_reservations', 'edit'),
                    ('inventory', 'view', 'stock_reservations', 'view'),
                    ('inventory', 'approve', 'stock_transfers', 'approve'),
                    ('inventory', 'create', 'stock_transfers', 'create'),
                    ('inventory', 'view', 'stock_transfers', 'view'),
                    ('inventory', 'approve', 'stocktakes', 'approve'),
                    ('inventory', 'create', 'stocktakes', 'create'),
                    ('inventory', 'view', 'stocktakes', 'view'),
                    ('settlements', 'approve', 'supplier_payments', 'approve'),
                    ('settlements', 'create', 'supplier_payments', 'create'),
                    ('settlements', 'export', 'supplier_payments', 'export'),
                    ('settlements', 'import', 'supplier_payments', 'import'),
                    ('settlements', 'view', 'supplier_payments', 'view'),
                    ('purchasing', 'create', 'supplier_quotes', 'create'),
                    ('purchasing', 'view', 'supplier_quotes', 'view'),
                    ('company_settings', 'edit', 'tax_units', 'edit'),
                    ('company_settings', 'export', 'tax_units', 'export'),
                    ('company_settings', 'view', 'tax_units', 'view'),
                    ('treasury', 'create', 'treasury_commitments', 'create'),
                    ('treasury', 'view', 'treasury_commitments', 'view'),
                    ('treasury', 'approve', 'treasury_documents', 'approve'),
                    ('treasury', 'create', 'treasury_documents', 'create'),
                    ('treasury', 'view', 'treasury_documents', 'view'),
                    ('treasury', 'approve', 'treasury_transfers', 'approve'),
                    ('treasury', 'create', 'treasury_transfers', 'create'),
                    ('treasury', 'view', 'treasury_transfers', 'view'),
                    ('tax', 'view', 'vat_reconciliation', 'view'),
                    ('tax', 'approve', 'vat_rules', 'approve'),
                    ('tax', 'create', 'vat_rules', 'create'),
                    ('tax', 'edit', 'vat_rules', 'edit'),
                    ('tax', 'view', 'vat_rules', 'view')
            ), base AS (
                SELECT entry->>0 AS module, entry->>1 AS action
                FROM access_profiles p CROSS JOIN LATERAL jsonb_array_elements(p.permissions) entry
                WHERE p.company_id = company_row.id AND (
                    (NOT member_row.profiles_configured AND p.id = member_row.role)
                    OR (member_row.profiles_configured AND EXISTS (SELECT 1 FROM membership_profiles mp WHERE mp.membership_id = member_row.id AND mp.profile_id = p.id))
                )
            ), raw_overrides AS MATERIALIZED (
                SELECT module, action, effect, row_number() OVER () AS ordinal
                FROM permission_overrides
                WHERE membership_id = member_row.id AND NOT member_row.profiles_configured
            ), expanded_overrides AS (
                SELECT module, action, effect, ordinal FROM raw_overrides
                UNION
                SELECT m.entity, m.action, o.effect, o.ordinal FROM raw_overrides o JOIN mapping m
                    ON m.parent = o.module AND m.legacy_action = o.action
            ), overrides AS (
                SELECT DISTINCT ON (module, action) module, action, effect
                FROM expanded_overrides ORDER BY module, action, ordinal DESC
            ), effective AS (
                (SELECT * FROM base UNION SELECT module, action FROM overrides WHERE effect = 'allow')
                EXCEPT SELECT module, action FROM overrides WHERE effect = 'deny'
            )
            SELECT coalesce(jsonb_agg(jsonb_build_array(module, action) ORDER BY module, action), '[]'::jsonb)
            INTO grants FROM effective
            WHERE (member_row.role IS DISTINCT FROM 'viewer' OR module NOT IN ('payroll', 'employees', 'employment_agreements', 'attendance', 'payslips', 'payroll_payments', 'employee_loans', 'payroll_remittances', 'insurance_lists', 'payroll_tax_lists'))
              AND (module NOT IN ('employees', 'employment_agreements', 'attendance', 'payslips', 'payroll_payments', 'employee_loans', 'payroll_remittances', 'insurance_lists', 'payroll_tax_lists') OR EXISTS (SELECT 1 FROM effective WHERE module = 'payroll' AND action = 'view'));
            SELECT coalesce(jsonb_agg(mp.profile_id ORDER BY mp.profile_id), '[]'::jsonb) INTO previous_ids
            FROM membership_profiles mp WHERE mp.membership_id = member_row.id;
            assigned_id := gen_random_uuid()::text;
            INSERT INTO access_profiles (company_id, id, name, permissions)
            VALUES (company_row.id, assigned_id, 'دسترسی اختصاصی ' || left(member_row.display_name, 60) || ' ' || assigned_id, grants);
            DELETE FROM membership_profiles WHERE membership_id = member_row.id;
            INSERT INTO membership_profiles (company_id, membership_id, profile_id)
            VALUES (company_row.id, member_row.id, assigned_id);
            UPDATE memberships SET profiles_configured = true, version = version + 1, updated_at = now() WHERE id = member_row.id;
            INSERT INTO access_audit_events (id, company_id, subject_user_id, event, detail)
            VALUES (gen_random_uuid(), company_row.id, member_row.user_id, 'member.profiles_migrated',
                    jsonb_build_object('profile_id', assigned_id, 'legacy_role', member_row.role, 'previous_profile_ids', previous_ids));
        END LOOP;
    END LOOP;
    PERFORM set_config('didban.company_id', '', true);
END $$;

DROP FUNCTION didban_user_companies(uuid);
ALTER TABLE memberships DROP COLUMN role, DROP COLUMN profiles_configured;
CREATE FUNCTION didban_user_companies(p_user_id uuid)
RETURNS TABLE (company_id uuid, name varchar, profile varchar)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT c.id, c.name, c.profile
    FROM memberships m JOIN companies c ON c.id = m.company_id
    WHERE m.user_id = p_user_id AND m.is_active AND c.status = 'active'
    ORDER BY c.name, c.id
$$;
REVOKE ALL ON FUNCTION didban_user_companies(uuid) FROM PUBLIC;
ALTER TABLE period_close_package_approvals ALTER COLUMN role DROP NOT NULL;
