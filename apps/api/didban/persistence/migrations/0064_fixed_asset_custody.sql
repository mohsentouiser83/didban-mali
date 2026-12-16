-- Keep physical location and responsibility changes independently of accounting entries.
CREATE TABLE fixed_asset_custody (
    company_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    moved_on date NOT NULL,
    location varchar(200) NOT NULL CHECK (length(btrim(location)) > 0),
    custodian varchar(200),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    recorded_by uuid NOT NULL REFERENCES users(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, asset_id, version),
    FOREIGN KEY (company_id, asset_id) REFERENCES fixed_assets(company_id, id)
);
ALTER TABLE fixed_asset_custody ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_asset_custody FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_asset_custody_company ON fixed_asset_custody
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
