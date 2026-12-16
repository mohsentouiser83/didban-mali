-- D11: preserve employment and attendance evidence, and bind payroll accruals to their source.
CREATE TABLE employment_agreement_versions (
    company_id uuid NOT NULL REFERENCES companies(id),
    employee_id uuid NOT NULL,
    employee_kind varchar(20) GENERATED ALWAYS AS ('employee'::varchar) STORED,
    version integer NOT NULL CHECK (version > 0),
    branch_id uuid,
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    signed_on date NOT NULL,
    effective_from date NOT NULL,
    effective_through date CHECK (effective_through >= effective_from),
    job_title varchar(200) NOT NULL CHECK (length(btrim(job_title)) > 0),
    workplace varchar(200) NOT NULL CHECK (length(btrim(workplace)) > 0),
    wage_basis varchar(10) NOT NULL CHECK (wage_basis IN ('monthly', 'daily', 'hourly', 'piecework')),
    base_wage_irr numeric NOT NULL CHECK (
        base_wage_irr > 0 AND base_wage_irr < 1e24 AND scale(base_wage_irr) = 0
    ),
    working_terms varchar(1000) NOT NULL CHECK (length(btrim(working_terms)) > 0),
    additional_terms varchar(1000),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, employee_id, version),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, employee_id, employee_kind)
        REFERENCES master_data_records(company_id, id, kind)
);

CREATE TABLE payroll_attendance_versions (
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    work_date date NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    agreement_version integer NOT NULL,
    regular_minutes integer NOT NULL CHECK (regular_minutes >= 0),
    overtime_minutes integer NOT NULL CHECK (overtime_minutes >= 0),
    paid_leave_minutes integer NOT NULL CHECK (paid_leave_minutes >= 0),
    unpaid_leave_minutes integer NOT NULL CHECK (unpaid_leave_minutes >= 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (regular_minutes + overtime_minutes + paid_leave_minutes + unpaid_leave_minutes <= 1440),
    PRIMARY KEY (company_id, employee_id, work_date, version),
    FOREIGN KEY (company_id, employee_id, agreement_version)
        REFERENCES employment_agreement_versions(company_id, employee_id, version)
);

CREATE TABLE payroll_slips (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    employee_id uuid NOT NULL,
    employee_kind varchar(20) GENERATED ALWAYS AS ('employee'::varchar) STORED,
    branch_id uuid,
    fiscal_year smallint NOT NULL,
    fiscal_month smallint NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, employee_id, fiscal_year, fiscal_month),
    FOREIGN KEY (company_id, employee_id, employee_kind)
        REFERENCES master_data_records(company_id, id, kind),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, fiscal_year, fiscal_month) REFERENCES fiscal_months(company_id, fiscal_year, month)
);

ALTER TABLE journals ADD COLUMN payroll_slip_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_payroll_slip_source
    FOREIGN KEY (company_id, payroll_slip_id) REFERENCES payroll_slips(company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_payroll_slip UNIQUE (company_id, payroll_slip_id);
ALTER TABLE journals ADD CONSTRAINT journals_payroll_slip_request CHECK (
    payroll_slip_id IS NULL OR (
        kind = 'manual' AND request_key = 'system:payroll:accrual:' || payroll_slip_id::text
        AND source_id IS NULL AND purchase_receipt_id IS NULL AND purchase_invoice_id IS NULL
        AND purchase_cost_id IS NULL AND stocktake_id IS NULL AND sales_dispatch_id IS NULL
        AND sales_invoice_id IS NULL AND sales_return_id IS NULL AND purchase_return_id IS NULL
        AND settlement_id IS NULL AND advance_application_id IS NULL AND treasury_dispatch_id IS NULL
        AND treasury_receipt_id IS NULL AND treasury_document_id IS NULL
        AND reverses_id IS NULL AND replaces_id IS NULL
    )
);

CREATE FUNCTION didban_guard_payroll_accrual() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.payroll_slip_id IS NULL THEN
        IF NEW.reverses_id IS NOT NULL AND EXISTS (
            SELECT 1 FROM journals AS prior
            WHERE prior.company_id = NEW.company_id AND prior.id = NEW.reverses_id
              AND prior.payroll_slip_id IS NOT NULL
        ) THEN
            RAISE EXCEPTION 'a payroll accrual requires a dedicated correction'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM payroll_slips AS slip
        JOIN fiscal_months AS month
          ON month.company_id = slip.company_id AND month.fiscal_year = slip.fiscal_year
          AND month.month = slip.fiscal_month
        JOIN journal_versions AS revision
          ON revision.company_id = NEW.company_id AND revision.journal_id = NEW.id
          AND revision.version = NEW.current_version
        WHERE slip.company_id = NEW.company_id AND slip.id = NEW.payroll_slip_id
          AND revision.is_confidential AND revision.branch_id IS NOT DISTINCT FROM slip.branch_id
          AND revision.document_date = month.end_date
          AND revision.operation->>'payroll_slip_id' = slip.id::text
    ) THEN
        RAISE EXCEPTION 'payroll accrual requires its exact confidential period evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_payroll_accrual_guard BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
    EXECUTE FUNCTION didban_guard_payroll_accrual();

ALTER TABLE employment_agreement_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE employment_agreement_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY employment_agreement_versions_company ON employment_agreement_versions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE payroll_attendance_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE payroll_attendance_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY payroll_attendance_versions_company ON payroll_attendance_versions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE payroll_slips ENABLE ROW LEVEL SECURITY;
ALTER TABLE payroll_slips FORCE ROW LEVEL SECURITY;
CREATE POLICY payroll_slips_company ON payroll_slips
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
