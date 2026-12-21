CREATE TABLE journal_range_locks (
    company_id uuid NOT NULL,
    id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    start_date date,
    end_date date,
    start_sequence bigint,
    end_sequence bigint,
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    actor_id uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    FOREIGN KEY (company_id, fiscal_year) REFERENCES fiscal_periods (company_id, fiscal_year),
    CHECK ((start_date IS NULL AND end_date IS NULL) OR
        (start_date IS NOT NULL AND end_date IS NOT NULL AND start_date <= end_date)),
    CHECK ((start_sequence IS NULL AND end_sequence IS NULL) OR
        (start_sequence IS NOT NULL AND end_sequence IS NOT NULL AND
         start_sequence > 0 AND start_sequence <= end_sequence)),
    CHECK (start_date IS NOT NULL OR start_sequence IS NOT NULL)
);
CREATE INDEX journal_range_locks_year_idx ON journal_range_locks (company_id, fiscal_year);
ALTER TABLE journal_range_locks ENABLE ROW LEVEL SECURITY;
ALTER TABLE journal_range_locks FORCE ROW LEVEL SECURITY;
CREATE POLICY journal_range_locks_company ON journal_range_locks
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE TABLE journal_range_reopens (
    company_id uuid NOT NULL,
    lock_id uuid NOT NULL,
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    actor_id uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, lock_id),
    FOREIGN KEY (company_id, lock_id) REFERENCES journal_range_locks (company_id, id)
);
ALTER TABLE journal_range_reopens ENABLE ROW LEVEL SECURITY;
ALTER TABLE journal_range_reopens FORCE ROW LEVEL SECURITY;
CREATE POLICY journal_range_reopens_company ON journal_range_reopens
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_journal_range_lock() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    revision journal_versions%ROWTYPE;
BEGIN
    IF OLD.posted_at IS NOT NULL OR NEW.posted_at IS NULL THEN
        RETURN NEW;
    END IF;
    SELECT * INTO STRICT revision FROM journal_versions
        WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    PERFORM 1 FROM fiscal_periods WHERE company_id = NEW.company_id
        AND fiscal_year = revision.fiscal_year FOR SHARE;
    IF EXISTS (
        SELECT 1 FROM journal_range_locks locked
        LEFT JOIN journal_range_reopens reopened ON reopened.company_id = locked.company_id
            AND reopened.lock_id = locked.id
        WHERE locked.company_id = NEW.company_id AND locked.fiscal_year = revision.fiscal_year
            AND reopened.lock_id IS NULL
            AND (revision.document_date BETWEEN locked.start_date AND locked.end_date
                 OR NEW.sequence BETWEEN locked.start_sequence AND locked.end_sequence)
    ) THEN
        RAISE EXCEPTION 'journal date or number is locked' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER journals_guard_range_lock BEFORE UPDATE ON journals
    FOR EACH ROW EXECUTE FUNCTION didban_guard_journal_range_lock();
