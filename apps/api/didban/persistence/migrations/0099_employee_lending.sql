CREATE TABLE employee_loans (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    employee_id uuid NOT NULL,
    employee_kind varchar(20) GENERATED ALWAYS AS ('employee'::varchar) STORED,
    branch_id uuid,
    kind varchar(10) NOT NULL CHECK (kind IN ('advance', 'loan')),
    agreed_on date NOT NULL,
    principal_irr numeric NOT NULL CHECK (
        principal_irr > 0 AND principal_irr < 1e24 AND scale(principal_irr) = 0
    ),
    reference varchar(120) NOT NULL,
    evidence varchar(240) NOT NULL,
    schedule jsonb NOT NULL CHECK (
        jsonb_typeof(schedule) = 'array' AND jsonb_array_length(schedule) BETWEEN 1 AND 120
    ),
    request_key varchar(160) NOT NULL,
    request_digest varchar(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, employee_id, reference),
    UNIQUE (company_id, employee_id, request_key),
    FOREIGN KEY (company_id, employee_id, employee_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id)
);

CREATE TABLE employee_loan_events (
    company_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    journal_version integer NOT NULL,
    loan_id uuid NOT NULL,
    kind varchar(20) NOT NULL CHECK (kind IN ('disbursement', 'cash_repayment', 'salary_offset')),
    document_date date NOT NULL,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    installment_position integer CHECK (installment_position BETWEEN 1 AND 120),
    payroll_slip_id uuid,
    principal_account_id uuid NOT NULL,
    CHECK ((kind = 'salary_offset') = (payroll_slip_id IS NOT NULL)),
    CHECK ((kind = 'disbursement') = (installment_position IS NULL)),
    PRIMARY KEY (company_id, journal_id),
    FOREIGN KEY (company_id, journal_id, journal_version)
        REFERENCES journal_versions (company_id, journal_id, version),
    FOREIGN KEY (company_id, loan_id) REFERENCES employee_loans (company_id, id),
    FOREIGN KEY (company_id, payroll_slip_id) REFERENCES payroll_slips (company_id, id),
    FOREIGN KEY (company_id, principal_account_id) REFERENCES chart_accounts (company_id, id)
);

CREATE UNIQUE INDEX employee_loan_disbursement
    ON employee_loan_events (company_id, loan_id) WHERE kind = 'disbursement';
CREATE INDEX employee_loan_history ON employee_loan_events (company_id, loan_id, document_date);
CREATE INDEX employee_loan_offsets ON employee_loan_events (company_id, payroll_slip_id)
    WHERE payroll_slip_id IS NOT NULL;

ALTER TABLE employee_loans ENABLE ROW LEVEL SECURITY;
ALTER TABLE employee_loans FORCE ROW LEVEL SECURITY;
CREATE POLICY employee_loans_company_scope ON employee_loans
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE employee_loan_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE employee_loan_events FORCE ROW LEVEL SECURITY;
CREATE POLICY employee_loan_events_company_scope ON employee_loan_events
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
