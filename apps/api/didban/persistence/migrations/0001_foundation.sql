-- Stage 1 foundation: durable outbox with company-scoped row-level security.

CREATE FUNCTION didban_current_company() RETURNS uuid
LANGUAGE sql STABLE AS $$
    SELECT NULLIF(current_setting('didban.company_id', true), '')::uuid
$$;

CREATE TABLE outbox_messages (
    id uuid PRIMARY KEY,
    company_id uuid,
    topic varchar(120) NOT NULL,
    request_key varchar(200) NOT NULL,
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    status varchar(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'processing', 'succeeded', 'failed')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    available_at timestamptz NOT NULL DEFAULT now(),
    locked_until timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz
);

-- One request identity per company scope and topic: retries never create a second effect.
CREATE UNIQUE INDEX outbox_messages_request_identity
    ON outbox_messages (COALESCE(company_id, '00000000-0000-0000-0000-000000000000'::uuid),
                        topic, request_key);
CREATE INDEX outbox_messages_due ON outbox_messages (status, available_at);

ALTER TABLE outbox_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbox_messages FORCE ROW LEVEL SECURITY;

-- Company rows are visible only inside that company's scope. Installation-level
-- rows (company_id IS NULL) are visible only outside any company scope.
CREATE POLICY outbox_company_isolation ON outbox_messages
    USING (
        (company_id IS NULL AND didban_current_company() IS NULL)
        OR company_id = didban_current_company()
    )
    WITH CHECK (
        (company_id IS NULL AND didban_current_company() IS NULL)
        OR company_id = didban_current_company()
    );
