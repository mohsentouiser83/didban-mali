CREATE TABLE fixed_asset_impairments (
    company_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    journal_version integer NOT NULL,
    asset_id uuid NOT NULL,
    effective_on date NOT NULL,
    contra_account_id uuid NOT NULL,
    change_irr numeric NOT NULL CHECK (change_irr <> 0 AND scale(change_irr) = 0),
    impairment_irr numeric NOT NULL CHECK (impairment_irr >= 0 AND scale(impairment_irr) = 0),
    accumulated_depreciation_irr numeric NOT NULL CHECK (
        accumulated_depreciation_irr >= 0 AND scale(accumulated_depreciation_irr) = 0
    ),
    current_depreciation_irr numeric NOT NULL CHECK (
        current_depreciation_irr >= 0 AND current_depreciation_irr <= accumulated_depreciation_irr
        AND scale(current_depreciation_irr) = 0
    ),
    carrying_irr numeric NOT NULL CHECK (carrying_irr >= 0 AND scale(carrying_irr) = 0),
    residual_irr numeric NOT NULL CHECK (
        residual_irr >= 0 AND residual_irr <= carrying_irr AND scale(residual_irr) = 0
    ),
    PRIMARY KEY (company_id, journal_id),
    UNIQUE (company_id, asset_id, effective_on),
    FOREIGN KEY (company_id, journal_id, journal_version)
        REFERENCES journal_versions (company_id, journal_id, version),
    FOREIGN KEY (company_id, asset_id) REFERENCES fixed_assets (company_id, id),
    FOREIGN KEY (company_id, contra_account_id) REFERENCES chart_accounts (company_id, id)
);

ALTER TABLE fixed_asset_impairments ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_asset_impairments FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_asset_impairments_company_scope ON fixed_asset_impairments
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
