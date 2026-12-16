CREATE TABLE report_deliveries (
    company_id uuid NOT NULL,
    id uuid NOT NULL,
    report_id uuid NOT NULL,
    report_version integer NOT NULL,
    report_digest char(64) NOT NULL,
    recipient_membership_id uuid NOT NULL,
    requested_by uuid NOT NULL REFERENCES users (id),
    request_key varchar(120) NOT NULL,
    channel varchar(10) NOT NULL CHECK (channel IN ('email', 'telegram', 'bale')),
    scheduled_for timestamptz NOT NULL,
    provider_request_id uuid NOT NULL,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, requested_by, request_key),
    FOREIGN KEY (company_id, report_id, report_version, report_digest)
        REFERENCES studio_report_versions (company_id, report_id, version, digest),
    FOREIGN KEY (company_id, recipient_membership_id) REFERENCES memberships (company_id, id),
    FOREIGN KEY (company_id, provider_request_id) REFERENCES provider_requests (company_id, id)
);

ALTER TABLE report_deliveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE report_deliveries FORCE ROW LEVEL SECURITY;
CREATE POLICY company_scope ON report_deliveries
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
