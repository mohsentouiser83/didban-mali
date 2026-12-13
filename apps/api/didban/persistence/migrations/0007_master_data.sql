CREATE TABLE company_currencies (
    company_id uuid NOT NULL REFERENCES companies (id),
    code varchar(3) NOT NULL CHECK (code ~ '^[A-Z]{3}$' AND code <> 'IRR'),
    name varchar(100) NOT NULL CHECK (length(btrim(name)) > 0),
    default_rate_source varchar(120) NOT NULL CHECK (length(btrim(default_rate_source)) > 0),
    version integer NOT NULL CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, code)
);

CREATE TABLE master_data_records (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    kind varchar(20) NOT NULL CHECK (
        kind IN (
            'counterparty', 'item', 'warehouse', 'bank_account', 'cash_box',
            'employee', 'project', 'cost_center', 'sales_channel'
        )
    ),
    code varchar(40) NOT NULL CHECK (length(btrim(code)) > 0),
    name varchar(200) NOT NULL CHECK (length(btrim(name)) > 0),
    branch_id uuid,
    currency_code varchar(3) CHECK (currency_code ~ '^[A-Z]{3}$'),
    foreign_currency_code varchar(3) GENERATED ALWAYS AS (nullif(currency_code, 'IRR')) STORED,
    unit varchar(40) CHECK (length(btrim(unit)) > 0),
    is_active boolean NOT NULL DEFAULT true,
    version integer NOT NULL CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, id, kind),
    CONSTRAINT master_data_record_code_unique UNIQUE (company_id, kind, code),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, foreign_currency_code) REFERENCES company_currencies (company_id, code),
    CHECK (branch_id IS NULL OR kind IN ('warehouse', 'bank_account', 'cash_box')),
    CHECK ((currency_code IS NOT NULL) = (kind IN ('bank_account', 'cash_box'))),
    CHECK ((unit IS NOT NULL) = (kind = 'item'))
);

CREATE INDEX master_data_records_branch ON master_data_records (company_id, branch_id);

ALTER TABLE company_currencies ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_currencies FORCE ROW LEVEL SECURITY;
CREATE POLICY company_currencies_company_isolation ON company_currencies
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE master_data_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE master_data_records FORCE ROW LEVEL SECURITY;
CREATE POLICY master_data_records_company_isolation ON master_data_records
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
