-- A contract price is applicable only to the sales order that uses that contract.
ALTER TABLE commercial_price_rules ADD COLUMN contract_id uuid;
ALTER TABLE commercial_price_rules ADD CONSTRAINT commercial_price_rule_contract
    FOREIGN KEY (company_id, contract_id) REFERENCES commercial_contracts (company_id, id);
CREATE INDEX commercial_price_rule_contract_lookup
    ON commercial_price_rules (company_id, contract_id, item_id, price_group, valid_from)
    WHERE contract_id IS NOT NULL;
