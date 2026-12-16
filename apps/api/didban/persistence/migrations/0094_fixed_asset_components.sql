ALTER TABLE fixed_assets
    ADD COLUMN parent_asset_id uuid,
    ADD FOREIGN KEY (company_id, parent_asset_id) REFERENCES fixed_assets (company_id, id),
    ADD CHECK (parent_asset_id IS NULL OR parent_asset_id <> id);

CREATE INDEX fixed_asset_components ON fixed_assets (company_id, parent_asset_id)
    WHERE parent_asset_id IS NOT NULL;
