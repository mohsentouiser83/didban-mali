CREATE TABLE sales_commission_terms (
    company_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    contract_version integer NOT NULL CHECK (contract_version > 0),
    payee_id uuid NOT NULL,
    payee_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    liability_account_id uuid NOT NULL,
    rate_percent numeric NOT NULL CHECK (
        rate_percent > 0 AND rate_percent <= 100 AND scale(rate_percent) <= 4
    ),
    evidence varchar(240) NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, contract_id, contract_version),
    FOREIGN KEY (company_id, contract_id) REFERENCES commercial_contracts (company_id, id),
    FOREIGN KEY (company_id, payee_id, payee_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, liability_account_id) REFERENCES chart_accounts (company_id, id)
);

CREATE TABLE sales_commission_postings (
    company_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    journal_version integer NOT NULL,
    invoice_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    contract_version integer NOT NULL,
    as_of date NOT NULL,
    change_irr numeric NOT NULL CHECK (change_irr <> 0 AND scale(change_irr) = 0),
    accrued_irr numeric NOT NULL CHECK (accrued_irr >= 0 AND scale(accrued_irr) = 0),
    PRIMARY KEY (company_id, journal_id),
    FOREIGN KEY (company_id, journal_id, journal_version)
        REFERENCES journal_versions (company_id, journal_id, version),
    FOREIGN KEY (company_id, invoice_id) REFERENCES sales_invoice_receivables (company_id, invoice_id),
    FOREIGN KEY (company_id, contract_id, contract_version)
        REFERENCES sales_commission_terms (company_id, contract_id, contract_version)
);
CREATE INDEX sales_commission_invoice_history ON sales_commission_postings (company_id, invoice_id, as_of);

ALTER TABLE sales_commission_terms ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_commission_terms FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_commission_terms_company_scope ON sales_commission_terms
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
ALTER TABLE sales_commission_postings ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_commission_postings FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_commission_postings_company_scope ON sales_commission_postings
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
