CREATE TABLE fiscal_periods (
    company_id uuid NOT NULL REFERENCES companies (id),
    fiscal_year smallint NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL CHECK (end_date > start_date),
    is_closed boolean NOT NULL DEFAULT false,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, fiscal_year)
);

ALTER TABLE fiscal_periods ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_periods FORCE ROW LEVEL SECURITY;
CREATE POLICY fiscal_periods_company_isolation ON fiscal_periods
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE TABLE fiscal_period_events (
    company_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    action varchar(10) NOT NULL CHECK (action IN ('created', 'closed', 'reopened')),
    reason varchar(500) CHECK (length(btrim(reason)) > 0),
    actor_id uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, fiscal_year, version),
    FOREIGN KEY (company_id, fiscal_year) REFERENCES fiscal_periods (company_id, fiscal_year),
    CHECK ((action = 'created' AND version = 1 AND reason IS NULL)
        OR (action <> 'created' AND version > 1 AND reason IS NOT NULL))
);

ALTER TABLE fiscal_period_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_period_events FORCE ROW LEVEL SECURITY;
CREATE POLICY fiscal_period_events_company_isolation ON fiscal_period_events
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
