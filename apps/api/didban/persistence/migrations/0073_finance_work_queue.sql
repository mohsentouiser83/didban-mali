CREATE TABLE finance_work_cases (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    request_key varchar(120) NOT NULL,
    request_digest char(64) NOT NULL,
    evidence jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, created_by, request_key)
);

CREATE TABLE finance_work_events (
    company_id uuid NOT NULL,
    case_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    owner_membership_id uuid NOT NULL,
    due_on date NOT NULL,
    status varchar(12) NOT NULL CHECK (status IN ('open', 'in_progress', 'resolved')),
    note varchar(500) NOT NULL,
    observed_irr numeric(38, 0),
    actor_id uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, case_id, version),
    FOREIGN KEY (company_id, case_id) REFERENCES finance_work_cases (company_id, id),
    FOREIGN KEY (company_id, owner_membership_id) REFERENCES memberships (company_id, id),
    CHECK (observed_irr IS NULL OR status = 'resolved')
);

DO $$
DECLARE
    scoped_table text;
BEGIN
    FOREACH scoped_table IN ARRAY ARRAY['finance_work_cases', 'finance_work_events'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format(
            'CREATE POLICY company_scope ON %I USING (company_id = didban_current_company()) '
            'WITH CHECK (company_id = didban_current_company())', scoped_table
        );
    END LOOP;
END;
$$;
