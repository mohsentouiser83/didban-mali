CREATE TABLE vat_rule_versions (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    item_id uuid NOT NULL,
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    direction varchar(8) NOT NULL CHECK (direction IN ('purchase', 'sale')),
    effective_from date NOT NULL,
    effective_through date NOT NULL CHECK (effective_through >= effective_from),
    version integer NOT NULL CHECK (version > 0),
    treatment varchar(12) NOT NULL CHECK (treatment IN ('taxable', 'exempt', 'zero_rated')),
    rate_percent numeric(7, 4) NOT NULL CHECK (rate_percent BETWEEN 0 AND 100),
    source_authority varchar(160) NOT NULL CHECK (length(btrim(source_authority)) > 0),
    source_reference varchar(240) NOT NULL CHECK (length(btrim(source_reference)) > 0),
    source_issued_on date NOT NULL,
    scope_evidence varchar(500) NOT NULL CHECK (length(btrim(scope_evidence)) > 0),
    digest char(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, item_id, direction, effective_from, version),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind),
    CHECK ((treatment = 'taxable') = (rate_percent > 0))
);

CREATE TABLE vat_rule_approvals (
    company_id uuid NOT NULL,
    rule_id uuid NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, rule_id),
    FOREIGN KEY (company_id, rule_id) REFERENCES vat_rule_versions (company_id, id)
);

ALTER TABLE vat_rule_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE vat_rule_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY vat_rule_versions_company ON vat_rule_versions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE vat_rule_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE vat_rule_approvals FORCE ROW LEVEL SECURITY;
CREATE POLICY vat_rule_approvals_company ON vat_rule_approvals
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
