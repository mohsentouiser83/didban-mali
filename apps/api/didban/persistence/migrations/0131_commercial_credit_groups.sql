-- Each group limit is an independent default for each member; individual limits take priority.
ALTER TABLE commercial_credit_limits ALTER COLUMN counterparty_id DROP NOT NULL;
ALTER TABLE commercial_credit_limits ADD COLUMN credit_group varchar(40);
ALTER TABLE commercial_credit_limits ADD CONSTRAINT commercial_credit_limit_scope
    CHECK ((counterparty_id IS NOT NULL AND credit_group IS NULL) OR
           (counterparty_id IS NULL AND credit_group IS NOT NULL AND length(btrim(credit_group)) > 0));
CREATE UNIQUE INDEX commercial_credit_group_start_unique
    ON commercial_credit_limits (company_id, credit_group, valid_from) WHERE credit_group IS NOT NULL;
