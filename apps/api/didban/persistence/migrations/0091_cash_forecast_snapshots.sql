CREATE TABLE cash_forecast_snapshots (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    as_of date NOT NULL,
    request_key varchar(120) NOT NULL,
    snapshot jsonb NOT NULL CHECK (jsonb_typeof(snapshot) = 'object'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, created_by, request_key)
);

CREATE INDEX cash_forecast_snapshots_as_of ON cash_forecast_snapshots (company_id, as_of);
ALTER TABLE cash_forecast_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE cash_forecast_snapshots FORCE ROW LEVEL SECURITY;
CREATE POLICY cash_forecast_snapshots_company_scope ON cash_forecast_snapshots
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
