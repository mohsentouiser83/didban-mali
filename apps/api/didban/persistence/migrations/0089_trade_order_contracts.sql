ALTER TABLE commercial_contracts ADD UNIQUE (company_id, id);

ALTER TABLE trade_orders
    ADD COLUMN contract_id uuid,
    ADD COLUMN contract_version integer,
    ADD FOREIGN KEY (company_id, contract_id) REFERENCES commercial_contracts (company_id, id),
    ADD CHECK (num_nonnulls(contract_id, contract_version) IN (0, 2));
