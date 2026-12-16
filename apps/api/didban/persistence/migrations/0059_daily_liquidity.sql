-- D13: preserve approved liquidity evidence independently of posting.
CREATE TABLE cash_balance_verifications (
    company_id uuid NOT NULL REFERENCES companies(id),
    instrument_id uuid NOT NULL,
    instrument_kind varchar(20) NOT NULL CHECK (instrument_kind IN ('bank_account', 'cash_box')),
    balance_date date NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    account_id uuid NOT NULL,
    balance_irr numeric NOT NULL CHECK (abs(balance_irr) < 1e26 AND scale(balance_irr) = 0),
    restricted_irr numeric NOT NULL CHECK (
        scale(restricted_irr) = 0 AND restricted_irr BETWEEN 0 AND greatest(balance_irr, 0)
    ),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    verified_by uuid NOT NULL REFERENCES users(id),
    verified_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, instrument_id, balance_date, version),
    FOREIGN KEY (company_id, instrument_id, instrument_kind)
        REFERENCES master_data_records(company_id, id, kind),
    FOREIGN KEY (company_id, account_id) REFERENCES chart_accounts(company_id, id)
);

CREATE TABLE operating_cash_floor_versions (
    company_id uuid NOT NULL REFERENCES companies(id),
    version integer NOT NULL CHECK (version >= 1),
    floor_irr numeric CHECK (floor_irr >= 0 AND floor_irr < 1e26 AND scale(floor_irr) = 0),
    set_by uuid NOT NULL REFERENCES users(id),
    set_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, version)
);

ALTER TABLE cash_balance_verifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE cash_balance_verifications FORCE ROW LEVEL SECURITY;
CREATE POLICY cash_balance_verifications_company ON cash_balance_verifications
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE operating_cash_floor_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE operating_cash_floor_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY operating_cash_floor_versions_company ON operating_cash_floor_versions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
