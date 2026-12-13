CREATE TABLE provider_requests (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    connection_id uuid NOT NULL,
    family varchar(20) NOT NULL,
    operation varchar(20) NOT NULL,
    intent_key varchar(120) NOT NULL CHECK (length(btrim(intent_key)) > 0),
    payload_digest varchar(64) NOT NULL CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
    requested_by uuid NOT NULL REFERENCES users(id),
    permission_module varchar(40) NOT NULL,
    permission_action varchar(20) NOT NULL,
    current_version integer NOT NULL CHECK (current_version > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, connection_id, family, operation, intent_key),
    CHECK (
        (family IN ('bank', 'store', 'pos', 'gateway') AND operation = 'fetch')
        OR (family = 'fiscal' AND operation IN ('submit', 'inquire'))
        OR (family = 'email' AND operation IN ('send', 'inquire'))
        OR (family = 'messaging' AND operation IN ('fetch', 'send', 'inquire'))
        OR (family = 'ai' AND operation = 'infer')
    )
);

CREATE TABLE provider_request_events (
    company_id uuid NOT NULL,
    request_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    state varchar(20) NOT NULL CHECK (state IN (
        'queued', 'in_flight', 'accepted', 'rejected', 'retryable', 'renewal_required',
        'inquiry_required'
    )),
    reason varchar(60),
    reference varchar(160),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, request_id, version),
    FOREIGN KEY (company_id, request_id) REFERENCES provider_requests(company_id, id)
);

ALTER TABLE provider_requests
    ADD FOREIGN KEY (company_id, id, current_version)
    REFERENCES provider_request_events(company_id, request_id, version)
    DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE provider_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE provider_requests FORCE ROW LEVEL SECURITY;
CREATE POLICY provider_request_company_scope ON provider_requests
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE provider_request_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE provider_request_events FORCE ROW LEVEL SECURITY;
CREATE POLICY provider_request_event_company_scope ON provider_request_events
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
