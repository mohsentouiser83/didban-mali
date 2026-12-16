CREATE TABLE period_close_packages (
    company_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    period_version integer NOT NULL,
    request_key varchar(120) NOT NULL CHECK (length(btrim(request_key)) > 0),
    digest char(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    snapshot jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    capture_xid xid8 NOT NULL DEFAULT pg_current_xact_id(),
    PRIMARY KEY (company_id, fiscal_year, version),
    UNIQUE (company_id, fiscal_year, request_key),
    UNIQUE (company_id, fiscal_year, version, digest),
    FOREIGN KEY (company_id, fiscal_year, period_version)
        REFERENCES fiscal_period_events (company_id, fiscal_year, version)
);

CREATE TABLE period_close_package_journals (
    company_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    package_version integer NOT NULL,
    journal_id uuid NOT NULL,
    journal_version integer NOT NULL,
    category varchar(12) NOT NULL CHECK (category IN ('opening', 'closing', 'adjustment', 'activity')),
    PRIMARY KEY (company_id, fiscal_year, package_version, journal_id),
    FOREIGN KEY (company_id, fiscal_year, package_version)
        REFERENCES period_close_packages (company_id, fiscal_year, version),
    FOREIGN KEY (company_id, journal_id, journal_version)
        REFERENCES journal_versions (company_id, journal_id, version)
);

CREATE TABLE period_close_package_approvals (
    company_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    package_version integer NOT NULL,
    approved_digest char(64) NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    membership_id uuid NOT NULL,
    role varchar(20) NOT NULL,
    permission_source varchar(20) NOT NULL CHECK (permission_source IN ('role_default', 'member_override')),
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, fiscal_year, package_version),
    FOREIGN KEY (company_id, fiscal_year, package_version, approved_digest)
        REFERENCES period_close_packages (company_id, fiscal_year, version, digest),
    FOREIGN KEY (company_id, membership_id) REFERENCES memberships (company_id, id)
);

DO $$
DECLARE
    scoped_table text;
BEGIN
    FOREACH scoped_table IN ARRAY ARRAY[
        'period_close_packages', 'period_close_package_journals', 'period_close_package_approvals'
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


CREATE FUNCTION didban_guard_period_close_package_journal() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM period_close_packages AS package
        JOIN journals AS journal
          ON journal.company_id = package.company_id AND journal.id = NEW.journal_id
        JOIN journal_versions AS revision
          ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
         AND revision.version = journal.current_version
        WHERE package.company_id = NEW.company_id AND package.fiscal_year = NEW.fiscal_year
          AND package.version = NEW.package_version AND package.capture_xid = pg_current_xact_id()
          AND journal.posted_at IS NOT NULL AND revision.fiscal_year = NEW.fiscal_year
          AND revision.version = NEW.journal_version
    ) THEN
        RAISE EXCEPTION 'a close package may only capture posted journals of its fiscal year at creation'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER period_close_package_journals_guard BEFORE INSERT ON period_close_package_journals
    FOR EACH ROW EXECUTE FUNCTION didban_guard_period_close_package_journal();
