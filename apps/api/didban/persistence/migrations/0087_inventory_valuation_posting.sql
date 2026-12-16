ALTER TABLE inventory_valuation_actions
    ADD COLUMN branch_id uuid,
    ADD COLUMN journal_id uuid,
    ADD FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    ADD FOREIGN KEY (company_id, journal_id) REFERENCES journals (company_id, id),
    ADD UNIQUE (company_id, journal_id);
