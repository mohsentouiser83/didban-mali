CREATE TABLE counterparty_commercial_profiles (
    company_id uuid NOT NULL REFERENCES companies(id),
    counterparty_id uuid NOT NULL,
    counterparty_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    version integer NOT NULL CHECK (version > 0),
    role varchar(12) NOT NULL CHECK (role IN ('customer','supplier','both')),
    details jsonb NOT NULL CHECK (jsonb_typeof(details) = 'object'),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, counterparty_id, version),
    FOREIGN KEY (company_id, counterparty_id, counterparty_kind)
        REFERENCES master_data_records (company_id, id, kind)
);
ALTER TABLE counterparty_commercial_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE counterparty_commercial_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY counterparty_commercial_profiles_company ON counterparty_commercial_profiles
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
