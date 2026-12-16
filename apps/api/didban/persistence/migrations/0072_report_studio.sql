CREATE TABLE studio_reports (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    owner_id uuid NOT NULL REFERENCES users (id),
    request_key varchar(120) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, owner_id, request_key)
);

CREATE TABLE studio_report_versions (
    company_id uuid NOT NULL,
    report_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    digest char(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    definition jsonb NOT NULL,
    snapshot jsonb NOT NULL,
    captured_branches uuid[],
    captured_payroll boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, report_id, version),
    UNIQUE (company_id, report_id, version, digest),
    FOREIGN KEY (company_id, report_id) REFERENCES studio_reports (company_id, id)
);

CREATE TABLE studio_report_approvals (
    company_id uuid NOT NULL,
    report_id uuid NOT NULL,
    version integer NOT NULL,
    digest char(64) NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    membership_id uuid NOT NULL,
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, report_id, version),
    FOREIGN KEY (company_id, report_id, version, digest)
        REFERENCES studio_report_versions (company_id, report_id, version, digest),
    FOREIGN KEY (company_id, membership_id) REFERENCES memberships (company_id, id)
);

DO $$
DECLARE
    scoped_table text;
BEGIN
    FOREACH scoped_table IN ARRAY ARRAY[
        'studio_reports', 'studio_report_versions', 'studio_report_approvals'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format(
            'CREATE POLICY company_scope ON %I USING (company_id = didban_current_company()) '
            'WITH CHECK (company_id = didban_current_company())', scoped_table
        );
    END LOOP;
END;
$$;
