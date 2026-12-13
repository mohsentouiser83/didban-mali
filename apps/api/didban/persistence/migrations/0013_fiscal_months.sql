-- D30: monthly posting locks inside each fiscal year (extends D26).
-- Months follow the fiscal year's D24 calendar. A month lock blocks posting
-- dated in that month; a year closes only when all its months are closed.
CREATE TABLE fiscal_months (
    company_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    month smallint NOT NULL CHECK (month BETWEEN 1 AND 12),
    start_date date NOT NULL,
    end_date date NOT NULL CHECK (end_date >= start_date),
    is_closed boolean NOT NULL DEFAULT false,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, fiscal_year, month),
    UNIQUE (company_id, start_date),
    FOREIGN KEY (company_id, fiscal_year) REFERENCES fiscal_periods (company_id, fiscal_year)
);

CREATE TABLE fiscal_month_events (
    company_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    month smallint NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    action varchar(10) NOT NULL CHECK (action IN ('created', 'closed', 'reopened')),
    reason varchar(500) CHECK (length(btrim(reason)) > 0),
    actor_id uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, fiscal_year, month, version),
    FOREIGN KEY (company_id, fiscal_year, month)
        REFERENCES fiscal_months (company_id, fiscal_year, month),
    CHECK ((action = 'created' AND version = 1 AND reason IS NULL)
        OR (action <> 'created' AND version > 1 AND reason IS NOT NULL))
);

ALTER TABLE fiscal_months ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_months FORCE ROW LEVEL SECURITY;
CREATE POLICY fiscal_months_company_isolation ON fiscal_months
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE fiscal_month_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_month_events FORCE ROW LEVEL SECURITY;
CREATE POLICY fiscal_month_events_company_isolation ON fiscal_month_events
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

-- Year and month locks stay consistent: a month cannot be open inside a closed
-- year, and a year cannot close while one of its months is open.
CREATE FUNCTION didban_guard_fiscal_month() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT NEW.is_closed AND EXISTS (
        SELECT 1 FROM fiscal_periods
        WHERE company_id = NEW.company_id AND fiscal_year = NEW.fiscal_year AND is_closed
    ) THEN
        RAISE EXCEPTION 'a month of a closed fiscal year cannot be open'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER fiscal_months_year_guard
    BEFORE INSERT OR UPDATE ON fiscal_months
    FOR EACH ROW EXECUTE FUNCTION didban_guard_fiscal_month();

CREATE FUNCTION didban_guard_fiscal_year_close() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.is_closed AND NOT OLD.is_closed AND (
        NOT EXISTS (
            SELECT 1 FROM fiscal_months
            WHERE company_id = NEW.company_id AND fiscal_year = NEW.fiscal_year
        )
        OR EXISTS (
            SELECT 1 FROM fiscal_months
            WHERE company_id = NEW.company_id AND fiscal_year = NEW.fiscal_year
              AND NOT is_closed
        )
    ) THEN
        RAISE EXCEPTION 'close every month before closing the fiscal year'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER fiscal_periods_month_guard
    BEFORE UPDATE ON fiscal_periods
    FOR EACH ROW EXECUTE FUNCTION didban_guard_fiscal_year_close();

-- Backfill the twelve months of existing years. Jalali months 1-6 have 31 days
-- and 7-11 have 30; Esfand takes the remainder of the year, so leap years need
-- no table here. A closed year's months start closed; the year's own history
-- keeps the original close evidence.
WITH periods AS (
    SELECT p.company_id, p.fiscal_year, p.start_date, p.end_date, p.is_closed,
           COALESCE(s.fiscal_year_start_month, 1) AS start_month
    FROM fiscal_periods AS p
    LEFT JOIN company_settings AS s ON s.company_id = p.company_id
), months AS (
    SELECT periods.*, slot.month,
           CASE WHEN (start_month + slot.month - 2) % 12 + 1 <= 6 THEN 31
                WHEN (start_month + slot.month - 2) % 12 + 1 <= 11 THEN 30 END AS days
    FROM periods CROSS JOIN generate_series(1, 12) AS slot (month)
), sized AS (
    SELECT months.*,
           COALESCE(days, (end_date - start_date + 1)
               - sum(days) OVER (PARTITION BY company_id, fiscal_year))::integer AS length
    FROM months
), placed AS (
    SELECT sized.*,
           (sum(length) OVER (PARTITION BY company_id, fiscal_year ORDER BY month))::integer
               AS through
    FROM sized
)
INSERT INTO fiscal_months (company_id, fiscal_year, month, start_date, end_date, is_closed)
SELECT company_id, fiscal_year, month::smallint,
       start_date + (through - length), start_date + through - 1, is_closed
FROM placed;

INSERT INTO fiscal_month_events (company_id, fiscal_year, month, version, action, actor_id)
SELECT month.company_id, month.fiscal_year, month.month, 1, 'created', event.actor_id
FROM fiscal_months AS month
JOIN fiscal_period_events AS event
  ON event.company_id = month.company_id AND event.fiscal_year = month.fiscal_year
 AND event.version = 1;

-- A posted journal records the month lock version it was posted under. Journals
-- posted before D30 keep a null value; every new posting must record it.
ALTER TABLE journals ADD COLUMN posted_month_version integer
    CHECK (posted_month_version >= 1);
ALTER TABLE journals ADD CONSTRAINT journals_month_version_only_when_posted
    CHECK (posted_at IS NOT NULL OR posted_month_version IS NULL);

CREATE OR REPLACE FUNCTION didban_guard_journal_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    revision journal_versions%ROWTYPE;
    period fiscal_periods%ROWTYPE;
    period_month fiscal_months%ROWTYPE;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.current_version <> 1 OR NEW.posted_at IS NOT NULL THEN
            RAISE EXCEPTION 'journal must start as a draft' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.posted_at IS NOT NULL OR (
        NEW.id, NEW.company_id, NEW.kind, NEW.request_key, NEW.request_digest,
        NEW.source_id, NEW.template_origin_id, NEW.reverses_id, NEW.replaces_id, NEW.created_by, NEW.created_at
    ) IS DISTINCT FROM (
        OLD.id, OLD.company_id, OLD.kind, OLD.request_key, OLD.request_digest,
        OLD.source_id, OLD.template_origin_id, OLD.reverses_id, OLD.replaces_id, OLD.created_by, OLD.created_at
    ) THEN
        RAISE EXCEPTION 'journal identity and posting history are fixed'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.posted_at IS NULL THEN
        IF NEW.current_version <> OLD.current_version + 1 THEN
            RAISE EXCEPTION 'journal revisions must be consecutive'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    SELECT * INTO revision FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    SELECT * INTO period FROM fiscal_periods
    WHERE company_id = NEW.company_id AND fiscal_year = revision.fiscal_year
    FOR SHARE;
    SELECT * INTO period_month FROM fiscal_months
    WHERE company_id = NEW.company_id AND fiscal_year = revision.fiscal_year
      AND revision.document_date BETWEEN start_date AND end_date
    FOR SHARE;
    IF NEW.current_version <> OLD.current_version
        OR NEW.approval->>'digest' IS DISTINCT FROM revision.digest
        OR period.is_closed IS DISTINCT FROM false
        OR NEW.posted_period_version IS DISTINCT FROM period.version
        OR period_month.is_closed IS DISTINCT FROM false
        OR NEW.posted_month_version IS DISTINCT FROM period_month.version
        OR NOT (revision.document_date BETWEEN period.start_date AND period.end_date)
        OR NOT EXISTS (
            SELECT 1 FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version AND NOT is_replacement
        )
        OR EXISTS (
            SELECT 1 FROM journal_lines AS line
            JOIN chart_accounts AS account
              ON account.company_id = line.company_id AND account.id = line.account_id
            WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
              AND line.version = NEW.current_version
              AND (account.level <> 'subsidiary' OR account.code <> line.account_code)
        )
        OR EXISTS (
            SELECT 1 FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version
            GROUP BY is_replacement
            HAVING sum(CASE side WHEN 'debit' THEN amount_irr ELSE -amount_irr END) <> 0
        ) THEN
        RAISE EXCEPTION 'posting requires an approved balanced revision in an open period'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
