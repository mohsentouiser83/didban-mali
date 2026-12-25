ALTER TABLE fixed_asset_categories
    ADD COLUMN life_days integer CHECK (life_days BETWEEN 1 AND 365250),
    ADD COLUMN depreciation_method varchar(24) CHECK (depreciation_method IN (
        'straight_line', 'declining_balance', 'double_declining', 'sum_of_years', 'units_of_production'
    )),
    ADD CONSTRAINT fixed_asset_category_policy CHECK (
        (life_days IS NULL AND depreciation_method IS NULL) OR
        (life_days IS NOT NULL AND depreciation_method IS NOT NULL AND expense_account_id IS NOT NULL)
    );

ALTER TABLE fixed_asset_services
    DROP CONSTRAINT fixed_asset_services_method_check,
    DROP CONSTRAINT fixed_asset_services_check,
    ALTER COLUMN method TYPE varchar(24),
    ADD COLUMN expected_units numeric,
    ADD CONSTRAINT fixed_asset_services_method_check CHECK (method IN (
        'nondepreciable', 'straight_line', 'declining_balance', 'double_declining',
        'sum_of_years', 'units_of_production'
    )),
    ADD CONSTRAINT fixed_asset_services_life_check CHECK ((method <> 'nondepreciable') = (life_days IS NOT NULL)),
    ADD CONSTRAINT fixed_asset_services_units_check CHECK (
        (method = 'units_of_production') = (expected_units IS NOT NULL)
        AND expected_units > 0 AND expected_units < 1e24 AND scale(expected_units) = 0
    );

CREATE TABLE fixed_asset_production (
    company_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    fiscal_month smallint NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    units numeric NOT NULL CHECK (units >= 0 AND units < 1e24 AND scale(units) = 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    recorded_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, asset_id, fiscal_year, fiscal_month, version),
    FOREIGN KEY (company_id, asset_id) REFERENCES fixed_asset_services (company_id, asset_id),
    FOREIGN KEY (company_id, fiscal_year, fiscal_month) REFERENCES fiscal_months (company_id, fiscal_year, month)
);
ALTER TABLE fixed_asset_production ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_asset_production FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_asset_production_company ON fixed_asset_production
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
