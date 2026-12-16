CREATE TABLE inventory_replenishment_policies (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    item_id uuid NOT NULL,
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    warehouse_id uuid NOT NULL,
    warehouse_kind varchar(20) GENERATED ALWAYS AS ('warehouse'::varchar) STORED,
    branch_id uuid,
    minimum_quantity numeric NOT NULL CHECK (minimum_quantity >= 0 AND scale(minimum_quantity) <= 6),
    maximum_quantity numeric NOT NULL CHECK (
        maximum_quantity > 0 AND maximum_quantity >= minimum_quantity
        AND maximum_quantity < 1e18 AND scale(maximum_quantity) <= 6
    ),
    lead_time_days integer NOT NULL CHECK (lead_time_days >= 0),
    enabled boolean NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    updated_by uuid NOT NULL REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT inventory_replenishment_policy_position
        UNIQUE NULLS NOT DISTINCT (company_id, warehouse_id, item_id, branch_id),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, warehouse_id, warehouse_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id)
);

ALTER TABLE inventory_replenishment_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_replenishment_policies FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_replenishment_policies_company ON inventory_replenishment_policies
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE replenishment_suggestions ENABLE ROW LEVEL SECURITY;
ALTER TABLE replenishment_suggestions FORCE ROW LEVEL SECURITY;
CREATE POLICY replenishment_suggestions_company ON replenishment_suggestions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
