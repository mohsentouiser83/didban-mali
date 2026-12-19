-- Company-wide rules remain applicable where a more specific eligible rule does not exist.
ALTER TABLE commercial_price_rules
    ADD COLUMN branch_id uuid,
    ADD COLUMN sales_channel_id uuid,
    ADD COLUMN sales_channel_kind varchar(20)
        GENERATED ALWAYS AS ('sales_channel'::varchar) STORED,
    ADD CONSTRAINT commercial_price_rule_branch FOREIGN KEY (company_id, branch_id)
        REFERENCES branches (company_id, id),
    ADD CONSTRAINT commercial_price_rule_channel FOREIGN KEY (company_id, sales_channel_id, sales_channel_kind)
        REFERENCES master_data_records (company_id, id, kind);
