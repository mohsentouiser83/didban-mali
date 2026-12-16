CREATE TABLE payroll_deduction_lists (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    fiscal_month smallint NOT NULL,
    branch_id uuid,
    kind varchar(10) NOT NULL CHECK (kind IN ('insurance', 'tax')),
    digest varchar(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    snapshot jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, digest),
    UNIQUE (company_id, id, digest),
    FOREIGN KEY (company_id, fiscal_year, fiscal_month)
        REFERENCES fiscal_months (company_id, fiscal_year, month),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id)
);

CREATE TABLE payroll_deduction_list_approvals (
    company_id uuid NOT NULL,
    list_id uuid NOT NULL,
    digest varchar(64) NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    membership_id uuid NOT NULL,
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, list_id),
    FOREIGN KEY (company_id, membership_id) REFERENCES memberships (company_id, id),
    FOREIGN KEY (company_id, list_id, digest)
        REFERENCES payroll_deduction_lists (company_id, id, digest)
);

ALTER TABLE payroll_deduction_lists ENABLE ROW LEVEL SECURITY;
ALTER TABLE payroll_deduction_lists FORCE ROW LEVEL SECURITY;
CREATE POLICY company_scope ON payroll_deduction_lists
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE payroll_deduction_list_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE payroll_deduction_list_approvals FORCE ROW LEVEL SECURITY;
CREATE POLICY company_scope ON payroll_deduction_list_approvals
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
