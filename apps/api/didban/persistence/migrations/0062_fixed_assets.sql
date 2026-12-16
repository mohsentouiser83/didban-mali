-- Fixed asset register, source allocations and posted depreciation.
CREATE TABLE fixed_asset_categories (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    code varchar(40) NOT NULL CHECK (length(btrim(code)) > 0),
    name varchar(200) NOT NULL CHECK (length(btrim(name)) > 0),
    cost_account_id uuid NOT NULL,
    accumulated_account_id uuid,
    expense_account_id uuid,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, code),
    CHECK ((accumulated_account_id IS NULL) = (expense_account_id IS NULL)),
    CHECK (cost_account_id <> accumulated_account_id AND cost_account_id <> expense_account_id
        AND accumulated_account_id <> expense_account_id),
    FOREIGN KEY (company_id, cost_account_id) REFERENCES chart_accounts(company_id, id),
    FOREIGN KEY (company_id, accumulated_account_id) REFERENCES chart_accounts(company_id, id),
    FOREIGN KEY (company_id, expense_account_id) REFERENCES chart_accounts(company_id, id)
);

CREATE TABLE fixed_assets (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    category_id uuid NOT NULL,
    code varchar(40) NOT NULL CHECK (length(btrim(code)) > 0),
    name varchar(200) NOT NULL CHECK (length(btrim(name)) > 0),
    serial_number varchar(120),
    location varchar(200) NOT NULL CHECK (length(btrim(location)) > 0),
    custodian varchar(200),
    branch_id uuid,
    acquired_on date NOT NULL,
    recognized_on date NOT NULL,
    basis varchar(10) NOT NULL CHECK (basis IN ('acquired', 'opening')),
    source_journal_id uuid NOT NULL,
    source_version integer NOT NULL CHECK (source_version > 0),
    cost_position integer NOT NULL CHECK (cost_position > 0),
    accumulated_position integer CHECK (accumulated_position > 0),
    cost_irr numeric NOT NULL CHECK (cost_irr > 0 AND cost_irr < 1e24 AND scale(cost_irr) = 0),
    opening_accumulated_irr numeric NOT NULL CHECK (
        opening_accumulated_irr BETWEEN 0 AND cost_irr AND scale(opening_accumulated_irr) = 0
    ),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, code),
    CHECK ((opening_accumulated_irr = 0) = (accumulated_position IS NULL)),
    CHECK (basis = 'opening' OR (acquired_on = recognized_on AND opening_accumulated_irr = 0)),
    CHECK (acquired_on <= recognized_on),
    FOREIGN KEY (company_id, category_id) REFERENCES fixed_asset_categories(company_id, id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, source_journal_id, source_version)
        REFERENCES journal_versions(company_id, journal_id, version)
);
CREATE INDEX fixed_assets_source ON fixed_assets (company_id, source_journal_id);

CREATE TABLE fixed_asset_services (
    company_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    in_service_on date NOT NULL,
    method varchar(15) NOT NULL CHECK (method IN ('straight_line', 'nondepreciable')),
    life_days integer CHECK (life_days BETWEEN 1 AND 365250),
    residual_irr numeric NOT NULL CHECK (residual_irr >= 0 AND residual_irr < 1e24 AND scale(residual_irr) = 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    recorded_by uuid NOT NULL REFERENCES users(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, asset_id),
    CHECK ((method = 'straight_line') = (life_days IS NOT NULL)),
    FOREIGN KEY (company_id, asset_id) REFERENCES fixed_assets(company_id, id)
);

CREATE TABLE fixed_asset_depreciations (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    fiscal_month smallint NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, asset_id, fiscal_year, fiscal_month),
    FOREIGN KEY (company_id, asset_id) REFERENCES fixed_asset_services(company_id, asset_id),
    FOREIGN KEY (company_id, fiscal_year, fiscal_month)
        REFERENCES fiscal_months(company_id, fiscal_year, month)
);

ALTER TABLE journals ADD COLUMN fixed_asset_depreciation_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_fixed_asset_depreciation_source
    FOREIGN KEY (company_id, fixed_asset_depreciation_id) REFERENCES fixed_asset_depreciations(company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_fixed_asset_depreciation
    UNIQUE (company_id, fixed_asset_depreciation_id);
ALTER TABLE journals ADD CONSTRAINT journals_fixed_asset_depreciation_request CHECK (
    fixed_asset_depreciation_id IS NULL OR (
        kind = 'manual' AND request_key = 'system:asset:depreciation:' || fixed_asset_depreciation_id::text
        AND source_id IS NULL AND purchase_receipt_id IS NULL AND purchase_invoice_id IS NULL
        AND purchase_cost_id IS NULL AND stocktake_id IS NULL AND sales_dispatch_id IS NULL
        AND sales_invoice_id IS NULL AND sales_return_id IS NULL AND purchase_return_id IS NULL
        AND settlement_id IS NULL AND advance_application_id IS NULL AND treasury_dispatch_id IS NULL
        AND treasury_receipt_id IS NULL AND treasury_document_id IS NULL
        AND payroll_slip_id IS NULL AND payroll_payment_id IS NULL
        AND reverses_id IS NULL AND replaces_id IS NULL
    )
);

CREATE FUNCTION didban_guard_fixed_asset_source() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    source_account uuid;
    accumulated_account uuid;
    source_amount numeric;
    assigned numeric;
BEGIN
    SELECT category.cost_account_id, category.accumulated_account_id
    INTO STRICT source_account, accumulated_account
    FROM fixed_asset_categories AS category
    WHERE category.company_id = NEW.company_id AND category.id = NEW.category_id;

    PERFORM 1 FROM journals WHERE company_id = NEW.company_id AND id = NEW.source_journal_id
      AND current_version = NEW.source_version AND posted_at IS NOT NULL AND reverses_id IS NULL
    FOR UPDATE;
    IF NOT FOUND OR EXISTS (
        SELECT 1 FROM journals WHERE company_id = NEW.company_id
          AND reverses_id = NEW.source_journal_id AND posted_at IS NOT NULL
    ) OR NOT EXISTS (
        SELECT 1 FROM journal_versions AS revision WHERE revision.company_id = NEW.company_id
          AND revision.journal_id = NEW.source_journal_id AND revision.version = NEW.source_version
          AND revision.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND revision.document_date = NEW.recognized_on AND revision.is_opening = (NEW.basis = 'opening')
          AND NOT revision.is_confidential
    ) THEN
        RAISE EXCEPTION 'fixed asset requires effective posted source evidence' USING ERRCODE = 'check_violation';
    END IF;

    SELECT amount_irr INTO source_amount FROM journal_lines WHERE company_id = NEW.company_id
      AND journal_id = NEW.source_journal_id AND version = NEW.source_version
      AND position = NEW.cost_position AND NOT is_replacement
      AND account_id = source_account AND side = 'debit';
    SELECT coalesce(sum(cost_irr), 0) INTO assigned FROM fixed_assets WHERE company_id = NEW.company_id
      AND source_journal_id = NEW.source_journal_id AND cost_position = NEW.cost_position;
    IF source_amount IS NULL OR NEW.cost_irr + assigned > source_amount THEN
        RAISE EXCEPTION 'fixed asset exceeds the posted cost line' USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.accumulated_position IS NOT NULL THEN
        SELECT amount_irr INTO source_amount FROM journal_lines WHERE company_id = NEW.company_id
          AND journal_id = NEW.source_journal_id AND version = NEW.source_version
          AND position = NEW.accumulated_position AND NOT is_replacement
          AND account_id = accumulated_account AND side = 'credit';
        SELECT coalesce(sum(opening_accumulated_irr), 0) INTO assigned FROM fixed_assets
        WHERE company_id = NEW.company_id AND source_journal_id = NEW.source_journal_id
          AND accumulated_position = NEW.accumulated_position;
        IF source_amount IS NULL OR NEW.opening_accumulated_irr + assigned > source_amount THEN
            RAISE EXCEPTION 'fixed asset exceeds the opening accumulated depreciation line'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER fixed_assets_source_guard BEFORE INSERT ON fixed_assets
    FOR EACH ROW EXECUTE FUNCTION didban_guard_fixed_asset_source();

CREATE FUNCTION didban_guard_asset_journal() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.reverses_id IS NOT NULL AND (
        EXISTS (SELECT 1 FROM fixed_assets WHERE company_id = NEW.company_id
                AND source_journal_id = NEW.reverses_id)
        OR EXISTS (SELECT 1 FROM journals WHERE company_id = NEW.company_id AND id = NEW.reverses_id
                   AND fixed_asset_depreciation_id IS NOT NULL)
    ) THEN
        RAISE EXCEPTION 'a fixed asset journal requires a linked asset correction'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.fixed_asset_depreciation_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM fixed_asset_depreciations AS depreciation
        JOIN fixed_assets AS asset ON asset.company_id = depreciation.company_id AND asset.id = depreciation.asset_id
        JOIN fiscal_months AS month ON month.company_id = depreciation.company_id
          AND month.fiscal_year = depreciation.fiscal_year AND month.month = depreciation.fiscal_month
        JOIN journal_versions AS revision ON revision.company_id = NEW.company_id
          AND revision.journal_id = NEW.id AND revision.version = NEW.current_version
        WHERE depreciation.company_id = NEW.company_id AND depreciation.id = NEW.fixed_asset_depreciation_id
          AND revision.branch_id IS NOT DISTINCT FROM asset.branch_id AND revision.document_date = month.end_date
          AND revision.operation->>'depreciation_id' = depreciation.id::text
    ) THEN
        RAISE EXCEPTION 'depreciation requires its asset, period and exact evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_asset_guard BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
    EXECUTE FUNCTION didban_guard_asset_journal();

ALTER TABLE fixed_asset_categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_asset_categories FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_asset_categories_company ON fixed_asset_categories
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE fixed_assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_assets FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_assets_company ON fixed_assets
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE fixed_asset_services ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_asset_services FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_asset_services_company ON fixed_asset_services
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE fixed_asset_depreciations ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_asset_depreciations FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_asset_depreciations_company ON fixed_asset_depreciations
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
