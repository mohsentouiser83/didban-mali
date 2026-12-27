CREATE TABLE payroll_annual_rules (
    company_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    rules jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, fiscal_year, version),
    FOREIGN KEY (company_id, fiscal_year) REFERENCES fiscal_periods(company_id, fiscal_year)
);

CREATE TABLE payroll_benefit_approvals (
    company_id uuid NOT NULL,
    id uuid NOT NULL,
    employee_id uuid NOT NULL,
    employee_kind varchar(20) GENERATED ALWAYS AS ('employee'::varchar) STORED,
    branch_id uuid,
    fiscal_year smallint NOT NULL,
    fiscal_month smallint CHECK (fiscal_month BETWEEN 1 AND 12),
    kind varchar(12) NOT NULL CHECK (kind IN ('holiday', 'severance', 'leave')),
    rules_version integer NOT NULL,
    digest varchar(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    snapshot jsonb NOT NULL,
    approved_by uuid NOT NULL REFERENCES users(id),
    membership_id uuid NOT NULL,
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE NULLS NOT DISTINCT (company_id, employee_id, fiscal_year, kind, fiscal_month),
    FOREIGN KEY (company_id, membership_id) REFERENCES memberships(company_id, id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, employee_id, employee_kind)
        REFERENCES master_data_records(company_id, id, kind),
    FOREIGN KEY (company_id, fiscal_year, fiscal_month)
        REFERENCES fiscal_months(company_id, fiscal_year, month),
    FOREIGN KEY (company_id, fiscal_year, rules_version)
        REFERENCES payroll_annual_rules(company_id, fiscal_year, version)
);

ALTER TABLE payroll_annual_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE payroll_annual_rules FORCE ROW LEVEL SECURITY;
CREATE POLICY payroll_annual_rules_company ON payroll_annual_rules
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE payroll_benefit_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE payroll_benefit_approvals FORCE ROW LEVEL SECURITY;
CREATE POLICY payroll_benefit_approvals_company ON payroll_benefit_approvals
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
