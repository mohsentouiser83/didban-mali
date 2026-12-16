CREATE TABLE finance_automation_rules (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    owner_id uuid NOT NULL REFERENCES users (id),
    request_key varchar(120) NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    enabled boolean NOT NULL DEFAULT true,
    definition jsonb NOT NULL,
    first_run_at timestamptz NOT NULL,
    interval_days integer CHECK (interval_days BETWEEN 1 AND 365),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, owner_id, request_key)
);

CREATE TABLE finance_automation_runs (
    company_id uuid NOT NULL,
    rule_id uuid NOT NULL,
    rule_version integer NOT NULL,
    due_at timestamptz NOT NULL,
    status varchar(12) NOT NULL CHECK (status IN ('succeeded', 'blocked')),
    result jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, rule_id, rule_version, due_at),
    FOREIGN KEY (company_id, rule_id) REFERENCES finance_automation_rules (company_id, id)
);

DO $$
DECLARE
    scoped_table text;
BEGIN
    FOREACH scoped_table IN ARRAY ARRAY['finance_automation_rules', 'finance_automation_runs'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format(
            'CREATE POLICY company_scope ON %I USING (company_id = didban_current_company()) '
            'WITH CHECK (company_id = didban_current_company())', scoped_table
        );
    END LOOP;
END;
$$;
