-- Stage 3: bank statement intake and explicit reconciliation against the ledger.
-- A statement line records one bank value date and signed amount. Matching links
-- it to one exact posted journal line version; an explanation records why a line
-- without any match has no ledger counterpart. Neither posts an accounting entry.

CREATE TABLE bank_statement_lines (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    bank_account_id uuid NOT NULL,
    bank_account_kind varchar(20) GENERATED ALWAYS AS ('bank_account'::varchar) STORED,
    value_date date NOT NULL,
    amount_irr numeric(26, 0) NOT NULL CHECK (amount_irr <> 0),
    external_id varchar(200) NOT NULL CHECK (length(btrim(external_id)) > 0),
    description varchar(500) NOT NULL CHECK (length(btrim(description)) > 0),
    status varchar(12) NOT NULL DEFAULT 'unmatched'
        CHECK (status IN ('unmatched', 'partial', 'matched', 'explained')),
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, request_key),
    UNIQUE (company_id, bank_account_id, external_id),
    FOREIGN KEY (company_id, bank_account_id, bank_account_kind)
        REFERENCES master_data_records (company_id, id, kind)
);

CREATE INDEX bank_statement_lines_listing
    ON bank_statement_lines (company_id, bank_account_id, value_date DESC, id DESC);

CREATE TABLE reconciliation_matches (
    company_id uuid NOT NULL,
    statement_line_id uuid NOT NULL,
    position integer NOT NULL CHECK (position >= 1),
    journal_id uuid NOT NULL,
    journal_version integer NOT NULL CHECK (journal_version >= 1),
    journal_position integer NOT NULL CHECK (journal_position >= 1),
    matched_amount_irr numeric(26, 0) NOT NULL CHECK (matched_amount_irr > 0),
    note varchar(500),
    matched_by uuid NOT NULL REFERENCES users (id),
    matched_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, statement_line_id, position),
    FOREIGN KEY (company_id, statement_line_id)
        REFERENCES bank_statement_lines (company_id, id)
);

CREATE INDEX reconciliation_matches_journal_line
    ON reconciliation_matches (company_id, journal_id, journal_version, journal_position);

CREATE TABLE reconciliation_explanations (
    company_id uuid NOT NULL,
    statement_line_id uuid NOT NULL,
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    explained_by uuid NOT NULL REFERENCES users (id),
    explained_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, statement_line_id),
    FOREIGN KEY (company_id, statement_line_id)
        REFERENCES bank_statement_lines (company_id, id)
);

ALTER TABLE bank_statement_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE bank_statement_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY bank_statement_lines_company_isolation ON bank_statement_lines
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE reconciliation_matches ENABLE ROW LEVEL SECURITY;
ALTER TABLE reconciliation_matches FORCE ROW LEVEL SECURITY;
CREATE POLICY reconciliation_matches_company_isolation ON reconciliation_matches
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE reconciliation_explanations ENABLE ROW LEVEL SECURITY;
ALTER TABLE reconciliation_explanations FORCE ROW LEVEL SECURITY;
CREATE POLICY reconciliation_explanations_company_isolation ON reconciliation_explanations
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

-- A match links one exact posted journal line of the same bank account and
-- direction and never exceeds the statement amount or the journal line amount.
CREATE FUNCTION didban_guard_reconciliation_match() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    line_amount numeric;
    line_account uuid;
    line_status varchar(12);
    journal_line_amount numeric;
    matched_on_line numeric;
    matched_on_journal_line numeric;
BEGIN
    -- Take the service's locks first, statement then journal line, so the
    -- status and totals below cannot change underneath this insert.
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.reconciliation.statement:' || NEW.company_id::text || ':'
        || NEW.statement_line_id::text, 0));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.reconciliation.line:' || NEW.company_id::text || ':' || NEW.journal_id::text
        || ':' || NEW.journal_version::text || ':' || NEW.journal_position::text, 0));

    SELECT statement.amount_irr, statement.bank_account_id, statement.status
    INTO line_amount, line_account, line_status
    FROM bank_statement_lines AS statement
    WHERE statement.company_id = NEW.company_id AND statement.id = NEW.statement_line_id;

    IF line_amount IS NULL THEN
        RAISE EXCEPTION 'a reconciliation match requires its statement line'
            USING ERRCODE = 'check_violation';
    END IF;
    IF line_status = 'explained' THEN
        RAISE EXCEPTION 'an explained statement line cannot be matched'
            USING ERRCODE = 'check_violation';
    END IF;

    SELECT line.amount_irr
    INTO journal_line_amount
    FROM journal_lines AS line
    JOIN journals AS journal
      ON journal.company_id = line.company_id AND journal.id = line.journal_id
    WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.journal_id
      AND line.version = NEW.journal_version AND line.position = NEW.journal_position
      AND NOT line.is_replacement
      AND journal.posted_at IS NOT NULL
      AND journal.current_version = line.version
      AND line_account IN (line.detail1_id, line.detail2_id)
      AND line.side = CASE WHEN line_amount > 0 THEN 'debit' ELSE 'credit' END;

    IF journal_line_amount IS NULL THEN
        RAISE EXCEPTION 'a reconciliation match requires a posted journal line of the same bank account and direction'
            USING ERRCODE = 'check_violation';
    END IF;

    SELECT coalesce(sum(matched_amount_irr), 0) INTO matched_on_line
    FROM reconciliation_matches
    WHERE company_id = NEW.company_id AND statement_line_id = NEW.statement_line_id;
    IF matched_on_line + NEW.matched_amount_irr > abs(line_amount) THEN
        RAISE EXCEPTION 'reconciliation matches exceed the statement amount'
            USING ERRCODE = 'check_violation';
    END IF;

    SELECT coalesce(sum(matched_amount_irr), 0) INTO matched_on_journal_line
    FROM reconciliation_matches
    WHERE company_id = NEW.company_id AND journal_id = NEW.journal_id
      AND journal_version = NEW.journal_version AND journal_position = NEW.journal_position;
    IF matched_on_journal_line + NEW.matched_amount_irr > journal_line_amount THEN
        RAISE EXCEPTION 'reconciliation matches exceed the journal line amount'
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER reconciliation_matches_guard BEFORE INSERT ON reconciliation_matches
    FOR EACH ROW EXECUTE FUNCTION didban_guard_reconciliation_match();

-- At commit, each affected statement line's status agrees with its matches and
-- explanation. An explained line has no match; a matched or partial line has no
-- explanation. The check runs for changes from any of the three tables.
CREATE FUNCTION didban_guard_bank_statement_status() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    target uuid;
    line_amount numeric;
    line_status varchar(12);
    matched numeric;
    explained boolean;
BEGIN
    target := (to_jsonb(NEW) ->> CASE
        WHEN TG_TABLE_NAME = 'bank_statement_lines' THEN 'id' ELSE 'statement_line_id' END
    )::uuid;

    SELECT amount_irr, status INTO line_amount, line_status
    FROM bank_statement_lines
    WHERE company_id = NEW.company_id AND id = target;
    SELECT coalesce(sum(matched_amount_irr), 0) INTO matched
    FROM reconciliation_matches
    WHERE company_id = NEW.company_id AND statement_line_id = target;
    SELECT EXISTS (
        SELECT 1 FROM reconciliation_explanations
        WHERE company_id = NEW.company_id AND statement_line_id = target
    ) INTO explained;

    IF line_status IS NULL
        OR (line_status = 'unmatched' AND (matched <> 0 OR explained))
        OR (line_status = 'partial'
            AND (matched = 0 OR matched >= abs(line_amount) OR explained))
        OR (line_status = 'matched' AND (matched <> abs(line_amount) OR explained))
        OR (line_status = 'explained' AND (matched <> 0 OR NOT explained))
    THEN
        RAISE EXCEPTION 'the statement status does not match its recorded matches'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER bank_statement_lines_status_guard
    AFTER INSERT OR UPDATE OF status ON bank_statement_lines
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION didban_guard_bank_statement_status();

CREATE CONSTRAINT TRIGGER reconciliation_matches_status_guard
    AFTER INSERT ON reconciliation_matches
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION didban_guard_bank_statement_status();

CREATE CONSTRAINT TRIGGER reconciliation_explanations_status_guard
    AFTER INSERT ON reconciliation_explanations
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION didban_guard_bank_statement_status();
