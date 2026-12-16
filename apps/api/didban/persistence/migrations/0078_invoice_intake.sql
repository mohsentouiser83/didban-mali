CREATE TABLE invoice_intake_sources (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    owner_id uuid NOT NULL REFERENCES users (id),
    trade_kind varchar(8) NOT NULL CHECK (trade_kind IN ('sale', 'purchase')),
    media_type varchar(32) NOT NULL,
    sha256 char(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    storage_key varchar(160) NOT NULL,
    size_bytes integer NOT NULL CHECK (size_bytes > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, owner_id, trade_kind, sha256)
);

CREATE TABLE invoice_intake_versions (
    company_id uuid NOT NULL,
    source_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    digest char(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    status varchar(20) NOT NULL CHECK (status IN ('queued', 'review', 'model_unavailable', 'draft_created')),
    snapshot jsonb NOT NULL,
    actor_id uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, source_id, version),
    FOREIGN KEY (company_id, source_id) REFERENCES invoice_intake_sources (company_id, id)
);

DO $$
DECLARE
    scoped_table text;
BEGIN
    FOREACH scoped_table IN ARRAY ARRAY['invoice_intake_sources', 'invoice_intake_versions'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format(
            'CREATE POLICY company_scope ON %I USING (company_id = didban_current_company()) '
            'WITH CHECK (company_id = didban_current_company())', scoped_table
        );
    END LOOP;
END;
$$;
