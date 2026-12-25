CREATE TABLE branch_insurance_units (
    company_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    insurance_code varchar(40) NOT NULL CHECK (length(btrim(insurance_code)) > 0),
    version integer NOT NULL CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, branch_id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id)
);

ALTER TABLE branch_insurance_units ENABLE ROW LEVEL SECURITY;
ALTER TABLE branch_insurance_units FORCE ROW LEVEL SECURITY;
CREATE POLICY branch_insurance_units_company_isolation ON branch_insurance_units
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
