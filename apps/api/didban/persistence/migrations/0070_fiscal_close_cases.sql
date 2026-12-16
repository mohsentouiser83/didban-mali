CREATE TABLE fiscal_close_cases (
    company_id uuid NOT NULL,
    id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    control varchar(32) NOT NULL,
    evidence_key varchar(160) NOT NULL CHECK (length(btrim(evidence_key)) > 0),
    description varchar(500) NOT NULL CHECK (length(btrim(description)) > 0),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, fiscal_year, control, evidence_key),
    FOREIGN KEY (company_id, fiscal_year) REFERENCES fiscal_periods (company_id, fiscal_year)
);

CREATE TABLE fiscal_close_case_events (
    company_id uuid NOT NULL,
    case_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    owner_membership_id uuid NOT NULL,
    status varchar(12) NOT NULL CHECK (status IN ('open', 'resolved')),
    note varchar(500) NOT NULL CHECK (length(btrim(note)) > 0),
    actor_id uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, case_id, version),
    FOREIGN KEY (company_id, case_id) REFERENCES fiscal_close_cases (company_id, id),
    FOREIGN KEY (company_id, owner_membership_id) REFERENCES memberships (company_id, id),
    CHECK (version > 1 OR status = 'open')
);

ALTER TABLE fiscal_close_cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_close_cases FORCE ROW LEVEL SECURITY;
CREATE POLICY fiscal_close_cases_company ON fiscal_close_cases
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE fiscal_close_case_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_close_case_events FORCE ROW LEVEL SECURITY;
CREATE POLICY fiscal_close_case_events_company ON fiscal_close_case_events
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
