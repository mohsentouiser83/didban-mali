-- Earlier child units have no company-wide factor. Do not infer it from individual items.
ALTER TABLE measurement_units ADD COLUMN base_quantity numeric;
ALTER TABLE measurement_units ADD CONSTRAINT measurement_unit_factor_check CHECK (
    base_quantity IS NULL OR (
        parent_id IS NOT NULL AND base_quantity > 0 AND base_quantity < 1e18
        AND scale(base_quantity) <= 6
    )
);
