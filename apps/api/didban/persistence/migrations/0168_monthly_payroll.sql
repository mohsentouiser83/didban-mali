ALTER TABLE employment_agreement_versions
    ADD COLUMN fixed_benefits_irr numeric CHECK (
        fixed_benefits_irr >= 0 AND fixed_benefits_irr < 1e24 AND scale(fixed_benefits_irr) = 0
    ),
    ADD COLUMN wage_day_minutes integer CHECK (wage_day_minutes BETWEEN 1 AND 1440);

CREATE TABLE payroll_monthly_work_versions (
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    employee_kind varchar(20) GENERATED ALWAYS AS ('employee'::varchar) STORED,
    fiscal_year smallint NOT NULL,
    fiscal_month smallint NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    branch_id uuid,
    method varchar(10) NOT NULL CHECK (method IN ('direct', 'daily')),
    snapshot jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, employee_id, fiscal_year, fiscal_month, version),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, employee_id, employee_kind)
        REFERENCES master_data_records(company_id, id, kind),
    FOREIGN KEY (company_id, fiscal_year, fiscal_month)
        REFERENCES fiscal_months(company_id, fiscal_year, month)
);

ALTER TABLE payroll_monthly_work_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE payroll_monthly_work_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY payroll_monthly_work_versions_company ON payroll_monthly_work_versions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
