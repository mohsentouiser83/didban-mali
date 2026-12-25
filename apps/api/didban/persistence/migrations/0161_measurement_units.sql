CREATE TABLE measurement_units (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    name varchar(40) NOT NULL CHECK (length(btrim(name)) > 0),
    parent_id uuid,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE NULLS NOT DISTINCT (company_id, parent_id, name),
    FOREIGN KEY (company_id, parent_id) REFERENCES measurement_units (company_id, id),
    CHECK (parent_id IS DISTINCT FROM id)
);

-- Existing item names are base units. Item-specific conversions remain in their profiles.
ALTER TABLE master_data_records NO FORCE ROW LEVEL SECURITY;
INSERT INTO measurement_units (id, company_id, name, created_by)
SELECT gen_random_uuid(), company_id, unit, updated_by
FROM (
    SELECT DISTINCT ON (company_id, unit) company_id, unit, updated_by
    FROM master_data_records
    WHERE kind = 'item'
    ORDER BY company_id, unit, created_at, id
) AS existing_units;
ALTER TABLE master_data_records FORCE ROW LEVEL SECURITY;

ALTER TABLE measurement_units ENABLE ROW LEVEL SECURITY;
ALTER TABLE measurement_units FORCE ROW LEVEL SECURITY;
CREATE POLICY measurement_units_company_isolation ON measurement_units
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE master_data_records
    ADD COLUMN secondary_unit varchar(40) CHECK (length(btrim(secondary_unit)) > 0),
    ADD COLUMN tax_item_id varchar(13) CHECK (tax_item_id ~ '^[0-9]{13}$'),
    ADD COLUMN vat_percent numeric CHECK (vat_percent BETWEEN 0 AND 100 AND scale(vat_percent) <= 4),
    ADD CHECK (kind = 'item' OR
        (secondary_unit IS NULL AND tax_item_id IS NULL AND vat_percent IS NULL)),
    ADD CHECK (secondary_unit IS NULL OR secondary_unit <> unit);
