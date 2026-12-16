CREATE TABLE assistant_threads (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    owner_id uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id)
);

CREATE TABLE assistant_requests (
    company_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    id uuid NOT NULL,
    request_key varchar(120) NOT NULL,
    request_digest char(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, thread_id, id),
    UNIQUE (company_id, thread_id, request_key),
    FOREIGN KEY (company_id, thread_id) REFERENCES assistant_threads (company_id, id)
);

CREATE TABLE assistant_request_events (
    company_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    request_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    status varchar(12) NOT NULL CHECK (status IN ('waiting', 'completed')),
    intent jsonb NOT NULL,
    result jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, thread_id, request_id, version),
    FOREIGN KEY (company_id, thread_id, request_id)
        REFERENCES assistant_requests (company_id, thread_id, id),
    CHECK ((status = 'completed') = (result IS NOT NULL))
);

DO $$
DECLARE
    scoped_table text;
BEGIN
    FOREACH scoped_table IN ARRAY ARRAY[
        'assistant_threads', 'assistant_requests', 'assistant_request_events'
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
