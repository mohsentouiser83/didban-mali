-- Fixed asset derecognition without proceeds, with a separate approved journal.
CREATE TABLE fixed_asset_retirements (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    retired_on date NOT NULL,
    reason varchar(240) NOT NULL CHECK (length(btrim(reason)) > 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    recorded_by uuid NOT NULL REFERENCES users(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, asset_id),
    FOREIGN KEY (company_id, asset_id) REFERENCES fixed_assets(company_id, id)
);
ALTER TABLE fixed_asset_retirements ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_asset_retirements FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_asset_retirements_company ON fixed_asset_retirements
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE journals ADD COLUMN fixed_asset_retirement_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_fixed_asset_retirement_source
    FOREIGN KEY (company_id, fixed_asset_retirement_id) REFERENCES fixed_asset_retirements(company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_fixed_asset_retirement
    UNIQUE (company_id, fixed_asset_retirement_id);
ALTER TABLE journals ADD CONSTRAINT journals_fixed_asset_retirement_request CHECK (
    fixed_asset_retirement_id IS NULL OR (
        kind = 'manual' AND request_key = 'system:asset:retirement:' || fixed_asset_retirement_id::text
        AND source_id IS NULL AND purchase_receipt_id IS NULL AND purchase_invoice_id IS NULL
        AND purchase_cost_id IS NULL AND stocktake_id IS NULL AND sales_dispatch_id IS NULL
        AND sales_invoice_id IS NULL AND sales_return_id IS NULL AND purchase_return_id IS NULL
        AND settlement_id IS NULL AND advance_application_id IS NULL AND treasury_dispatch_id IS NULL
        AND treasury_receipt_id IS NULL AND treasury_document_id IS NULL
        AND payroll_slip_id IS NULL AND payroll_payment_id IS NULL AND fixed_asset_depreciation_id IS NULL
        AND reverses_id IS NULL AND replaces_id IS NULL
    )
);

CREATE FUNCTION didban_guard_fixed_asset_retirement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    affected_asset uuid;
    effective_retirement date;
BEGIN
    IF NEW.reverses_id IS NOT NULL AND EXISTS (
        SELECT 1 FROM journals WHERE company_id = NEW.company_id AND id = NEW.reverses_id
          AND fixed_asset_retirement_id IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'a fixed asset retirement requires a linked asset correction'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.fixed_asset_retirement_id IS NOT NULL THEN
        SELECT asset_id, retired_on INTO STRICT affected_asset, effective_retirement
        FROM fixed_asset_retirements WHERE company_id = NEW.company_id AND id = NEW.fixed_asset_retirement_id;
    ELSIF NEW.fixed_asset_depreciation_id IS NOT NULL THEN
        SELECT asset_id INTO STRICT affected_asset FROM fixed_asset_depreciations
        WHERE company_id = NEW.company_id AND id = NEW.fixed_asset_depreciation_id;
    ELSE
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.fixed_asset.activity:' || NEW.company_id::text || ':' || affected_asset::text, 0
    ));
    IF NEW.fixed_asset_retirement_id IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1 FROM fixed_assets AS asset JOIN journal_versions AS revision
              ON revision.company_id = NEW.company_id AND revision.journal_id = NEW.id
              AND revision.version = NEW.current_version
            WHERE asset.company_id = NEW.company_id AND asset.id = affected_asset
              AND effective_retirement >= asset.recognized_on
              AND revision.branch_id IS NOT DISTINCT FROM asset.branch_id
              AND revision.document_date = effective_retirement
              AND revision.operation->>'retirement_id' = NEW.fixed_asset_retirement_id::text
        ) OR EXISTS (
            SELECT 1 FROM fixed_asset_depreciations AS depreciation
            JOIN journals AS journal ON journal.company_id = depreciation.company_id
              AND journal.fixed_asset_depreciation_id = depreciation.id AND journal.posted_at IS NOT NULL
            JOIN journal_versions AS revision ON revision.company_id = journal.company_id
              AND revision.journal_id = journal.id AND revision.version = journal.current_version
            WHERE depreciation.company_id = NEW.company_id AND depreciation.asset_id = affected_asset
              AND revision.document_date >= effective_retirement
        ) THEN
            RAISE EXCEPTION 'retirement requires matching evidence and no overlapping depreciation'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF EXISTS (
        SELECT 1 FROM fixed_asset_retirements AS retirement
        JOIN journals AS journal ON journal.company_id = retirement.company_id
          AND journal.fixed_asset_retirement_id = retirement.id AND journal.posted_at IS NOT NULL
        WHERE retirement.company_id = NEW.company_id AND retirement.asset_id = affected_asset
    ) THEN
        RAISE EXCEPTION 'a retired asset cannot be depreciated' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_fixed_asset_retirement_guard BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
    EXECUTE FUNCTION didban_guard_fixed_asset_retirement();

CREATE FUNCTION didban_guard_fixed_asset_retirement_edit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.fixed_asset.activity:' || OLD.company_id::text || ':' || OLD.asset_id::text, 0
    ));
    IF EXISTS (
        SELECT 1 FROM journals WHERE company_id = OLD.company_id
          AND fixed_asset_retirement_id = OLD.id AND posted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'a posted fixed asset retirement is immutable' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER fixed_asset_retirements_edit_guard BEFORE UPDATE ON fixed_asset_retirements
    FOR EACH ROW EXECUTE FUNCTION didban_guard_fixed_asset_retirement_edit();
