CREATE TABLE opening_balance_inputs (
    company_id uuid NOT NULL,
    fiscal_year integer NOT NULL,
    record_id uuid NOT NULL,
    balance_irr numeric(24, 0) CHECK (balance_irr > -1e24 AND balance_irr < 1e24),
    receivable_irr numeric(24, 0) CHECK (receivable_irr >= 0),
    payable_irr numeric(24, 0) CHECK (payable_irr >= 0),
    reference varchar(200) NOT NULL,
    updated_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, fiscal_year, record_id),
    FOREIGN KEY (company_id, fiscal_year) REFERENCES fiscal_periods (company_id, fiscal_year),
    FOREIGN KEY (company_id, record_id) REFERENCES master_data_records (company_id, id)
);

ALTER TABLE opening_balance_inputs ENABLE ROW LEVEL SECURITY;
ALTER TABLE opening_balance_inputs FORCE ROW LEVEL SECURITY;
CREATE POLICY opening_balance_inputs_company_isolation ON opening_balance_inputs
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
