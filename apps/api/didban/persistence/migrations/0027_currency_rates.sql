-- D20: immutable effective-dated foreign-currency rates and confirmations.
CREATE TABLE currency_rates (
    company_id uuid NOT NULL REFERENCES companies(id),
    currency_code varchar(3) NOT NULL,
    effective_date date NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    rate_irr numeric(30,10) NOT NULL CHECK (rate_irr > 0),
    source varchar(120) NOT NULL CHECK (length(btrim(source)) > 0),
    source_evidence varchar(500) NOT NULL CHECK (length(btrim(source_evidence)) > 0),
    is_manual boolean NOT NULL DEFAULT false,
    reason varchar(500),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(company_id, currency_code, effective_date, version),
    FOREIGN KEY(company_id, currency_code) REFERENCES company_currencies(company_id, code),
    CHECK (currency_code <> 'IRR'),
    CHECK (reason IS NULL OR length(btrim(reason)) > 0)
);
CREATE INDEX currency_rates_lookup ON currency_rates(company_id, currency_code, effective_date DESC, version DESC);

CREATE TABLE currency_rate_confirmations (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    currency_code varchar(3) NOT NULL,
    target_date date NOT NULL,
    rate_effective_date date NOT NULL,
    rate_version integer NOT NULL,
    rate_irr numeric(30,10) NOT NULL CHECK (rate_irr > 0),
    proposal boolean NOT NULL,
    source varchar(120) NOT NULL,
    evidence varchar(500) NOT NULL CHECK (length(btrim(evidence)) > 0),
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    confirmed_by uuid NOT NULL REFERENCES users(id),
    confirmed_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(company_id, currency_code, rate_effective_date, rate_version)
        REFERENCES currency_rates(company_id, currency_code, effective_date, version),
    UNIQUE(company_id, id)
);
CREATE INDEX currency_rate_confirmations_lookup
    ON currency_rate_confirmations(company_id, currency_code, target_date, confirmed_at DESC);

ALTER TABLE currency_rates ENABLE ROW LEVEL SECURITY;
ALTER TABLE currency_rates FORCE ROW LEVEL SECURITY;
CREATE POLICY currency_rates_company_isolation ON currency_rates
    USING(company_id = didban_current_company()) WITH CHECK(company_id = didban_current_company());
ALTER TABLE currency_rate_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE currency_rate_confirmations FORCE ROW LEVEL SECURITY;
CREATE POLICY currency_rate_confirmations_company_isolation ON currency_rate_confirmations
    USING(company_id = didban_current_company()) WITH CHECK(company_id = didban_current_company());
