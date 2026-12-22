CREATE TABLE access_profiles (
    company_id uuid NOT NULL REFERENCES companies(id),
    id varchar(40) NOT NULL,
    name varchar(120) NOT NULL CHECK (length(btrim(name)) > 0),
    permissions jsonb NOT NULL CHECK (jsonb_typeof(permissions) = 'array'),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, name)
);

ALTER TABLE memberships ADD COLUMN profiles_configured boolean NOT NULL DEFAULT false;

CREATE TABLE membership_profiles (
    company_id uuid NOT NULL,
    membership_id uuid NOT NULL,
    profile_id varchar(40) NOT NULL,
    PRIMARY KEY (membership_id, profile_id),
    FOREIGN KEY (company_id, membership_id) REFERENCES memberships(company_id, id),
    FOREIGN KEY (company_id, profile_id) REFERENCES access_profiles(company_id, id)
);

INSERT INTO access_profiles (company_id, id, name, permissions)
SELECT companies.id, defaults.id, defaults.name, defaults.permissions
FROM companies CROSS JOIN (VALUES
    ('finance_manager', 'مدیر مالی', '[["bank_accounts", "create"], ["bank_accounts", "delete"], ["bank_accounts", "edit"], ["bank_accounts", "export"], ["bank_accounts", "import"], ["bank_accounts", "view"], ["branches", "create"], ["branches", "delete"], ["branches", "edit"], ["branches", "export"], ["branches", "view"], ["budgets", "approve"], ["budgets", "create"], ["budgets", "edit"], ["budgets", "import"], ["budgets", "view"], ["cashboxes", "create"], ["cashboxes", "delete"], ["cashboxes", "edit"], ["cashboxes", "export"], ["cashboxes", "import"], ["cashboxes", "view"], ["chart_of_accounts", "create"], ["chart_of_accounts", "delete"], ["chart_of_accounts", "edit"], ["chart_of_accounts", "export"], ["chart_of_accounts", "import"], ["chart_of_accounts", "view"], ["company_settings", "edit"], ["company_settings", "export"], ["company_settings", "view"], ["counterparties", "create"], ["counterparties", "delete"], ["counterparties", "edit"], ["counterparties", "export"], ["counterparties", "import"], ["counterparties", "view"], ["dimensions", "create"], ["dimensions", "delete"], ["dimensions", "edit"], ["dimensions", "export"], ["dimensions", "import"], ["dimensions", "view"], ["fixed_assets", "approve"], ["fixed_assets", "create"], ["fixed_assets", "edit"], ["fixed_assets", "export"], ["fixed_assets", "import"], ["fixed_assets", "view"], ["inventory", "approve"], ["inventory", "create"], ["inventory", "delete"], ["inventory", "edit"], ["inventory", "import"], ["inventory", "view"], ["items", "create"], ["items", "delete"], ["items", "edit"], ["items", "export"], ["items", "import"], ["items", "view"], ["journals", "approve"], ["journals", "create"], ["journals", "delete"], ["journals", "edit"], ["journals", "export"], ["journals", "import"], ["journals", "post"], ["journals", "view"], ["members", "create"], ["members", "delete"], ["members", "edit"], ["members", "export"], ["members", "view"], ["payroll", "approve"], ["payroll", "create"], ["payroll", "delete"], ["payroll", "edit"], ["payroll", "export"], ["payroll", "import"], ["payroll", "post"], ["payroll", "view"], ["periods", "approve"], ["periods", "create"], ["periods", "edit"], ["periods", "export"], ["periods", "view"], ["purchasing", "approve"], ["purchasing", "create"], ["purchasing", "import"], ["purchasing", "view"], ["reconciliation", "approve"], ["reconciliation", "create"], ["reconciliation", "edit"], ["reconciliation", "export"], ["reconciliation", "import"], ["reconciliation", "view"], ["reports", "approve"], ["reports", "create"], ["reports", "delete"], ["reports", "edit"], ["reports", "export"], ["reports", "view"], ["sales", "approve"], ["sales", "approve_commission"], ["sales", "approve_discount"], ["sales", "create"], ["sales", "import"], ["sales", "view"], ["settlements", "approve"], ["settlements", "create"], ["settlements", "edit"], ["settlements", "export"], ["settlements", "import"], ["settlements", "view"], ["tax", "approve"], ["tax", "create"], ["tax", "edit"], ["tax", "export"], ["tax", "import"], ["tax", "view"], ["treasury", "approve"], ["treasury", "create"], ["treasury", "edit"], ["treasury", "export"], ["treasury", "import"], ["treasury", "view"], ["warehouses", "create"], ["warehouses", "delete"], ["warehouses", "edit"], ["warehouses", "export"], ["warehouses", "import"], ["warehouses", "view"]]'::jsonb),
    ('advisor', 'مشاور مالی', '[["bank_accounts", "view"], ["branches", "view"], ["cashboxes", "view"], ["chart_of_accounts", "create"], ["chart_of_accounts", "edit"], ["chart_of_accounts", "export"], ["chart_of_accounts", "import"], ["chart_of_accounts", "view"], ["company_settings", "view"], ["counterparties", "view"], ["dimensions", "view"], ["items", "view"], ["journals", "create"], ["journals", "edit"], ["journals", "export"], ["journals", "import"], ["journals", "view"], ["members", "view"], ["periods", "view"], ["reconciliation", "approve"], ["reconciliation", "create"], ["reconciliation", "edit"], ["reconciliation", "export"], ["reconciliation", "import"], ["reconciliation", "view"], ["reports", "create"], ["reports", "edit"], ["reports", "export"], ["reports", "view"], ["warehouses", "view"]]'::jsonb),
    ('owner', 'مالک', '[["bank_accounts", "export"], ["bank_accounts", "view"], ["branches", "create"], ["branches", "delete"], ["branches", "edit"], ["branches", "export"], ["branches", "view"], ["budgets", "view"], ["cashboxes", "export"], ["cashboxes", "view"], ["chart_of_accounts", "export"], ["chart_of_accounts", "view"], ["company_settings", "edit"], ["company_settings", "export"], ["company_settings", "view"], ["counterparties", "export"], ["counterparties", "view"], ["dimensions", "export"], ["dimensions", "view"], ["fixed_assets", "export"], ["fixed_assets", "view"], ["inventory", "view"], ["items", "export"], ["items", "view"], ["journals", "export"], ["journals", "view"], ["members", "create"], ["members", "delete"], ["members", "edit"], ["members", "export"], ["members", "view"], ["periods", "export"], ["periods", "view"], ["purchasing", "view"], ["reconciliation", "export"], ["reconciliation", "view"], ["reports", "export"], ["reports", "view"], ["sales", "view"], ["settlements", "export"], ["settlements", "view"], ["tax", "export"], ["tax", "view"], ["treasury", "export"], ["treasury", "view"], ["warehouses", "export"], ["warehouses", "view"]]'::jsonb),
    ('viewer', 'مشاهده‌گر', '[["bank_accounts", "view"], ["branches", "view"], ["budgets", "view"], ["cashboxes", "view"], ["chart_of_accounts", "view"], ["company_settings", "view"], ["counterparties", "view"], ["dimensions", "view"], ["fixed_assets", "view"], ["inventory", "view"], ["items", "view"], ["journals", "view"], ["members", "view"], ["periods", "view"], ["purchasing", "view"], ["reconciliation", "view"], ["reports", "view"], ["sales", "view"], ["settlements", "view"], ["tax", "view"], ["treasury", "view"], ["warehouses", "view"]]'::jsonb)
) AS defaults(id, name, permissions);

-- Assign an exact profile to every existing member. Retain old individual
-- overrides and their audit events as evidence. Members with overrides receive
-- their own reusable profile so their effective rights are preserved.
DO $$
DECLARE
    company_row record;
    member_row record;
    assigned_id varchar(40);
    exact_permissions jsonb;
BEGIN
    FOR company_row IN SELECT id FROM companies LOOP
        PERFORM set_config('didban.company_id', company_row.id::text, true);
        FOR member_row IN SELECT m.id, m.role, m.user_id, u.display_name
                          FROM memberships m JOIN users u ON u.id = m.user_id
                          WHERE m.company_id = company_row.id LOOP
            assigned_id := member_row.role;
            IF EXISTS (SELECT 1 FROM permission_overrides o WHERE o.membership_id = member_row.id) THEN
                assigned_id := member_row.id::text;
                SELECT coalesce(jsonb_agg(to_jsonb(ARRAY[module, action]) ORDER BY module, action), '[]'::jsonb)
                INTO exact_permissions
                FROM (
                    SELECT grant_entry->>0 AS module, grant_entry->>1 AS action
                    FROM access_profiles p CROSS JOIN LATERAL jsonb_array_elements(p.permissions) grant_entry
                    WHERE p.company_id = company_row.id AND p.id = member_row.role
                    UNION
                    SELECT module, action FROM permission_overrides
                    WHERE membership_id = member_row.id AND effect = 'allow'
                    EXCEPT
                    SELECT module, action FROM permission_overrides
                    WHERE membership_id = member_row.id AND effect = 'deny'
                ) effective
                WHERE member_row.role <> 'viewer' OR module <> 'payroll';
                INSERT INTO access_profiles (company_id, id, name, permissions)
                VALUES (company_row.id, assigned_id,
                        'دسترسی اختصاصی ' || left(member_row.display_name, 62) || ' ' || assigned_id,
                        exact_permissions);
            END IF;
            INSERT INTO membership_profiles (company_id, membership_id, profile_id)
            VALUES (company_row.id, member_row.id, assigned_id);
            UPDATE memberships SET profiles_configured = true, version = version + 1,
                updated_at = now() WHERE id = member_row.id;
            INSERT INTO access_audit_events (id, company_id, subject_user_id, event, detail)
            VALUES (gen_random_uuid(), company_row.id, member_row.user_id,
                    'member.profiles_migrated', jsonb_build_object('profile_id', assigned_id));
        END LOOP;
    END LOOP;
    PERFORM set_config('didban.company_id', '', true);
END $$;

ALTER TABLE access_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY access_profiles_company_isolation ON access_profiles
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE membership_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE membership_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY membership_profiles_company_isolation ON membership_profiles
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE period_close_package_approvals
    DROP CONSTRAINT period_close_package_approvals_permission_source_check,
    ADD CHECK (permission_source IN ('role_default', 'member_override', 'access_profile'));
