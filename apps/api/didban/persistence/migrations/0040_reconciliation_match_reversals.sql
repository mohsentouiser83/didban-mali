-- Reversals restore capacity while the original match and its evidence stay immutable.
CREATE TABLE reconciliation_match_reversals (
    company_id uuid NOT NULL,
    statement_line_id uuid NOT NULL,
    position integer NOT NULL,
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    reversed_by uuid NOT NULL REFERENCES users (id),
    reversed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, statement_line_id, position),
    FOREIGN KEY (company_id, statement_line_id, position)
        REFERENCES reconciliation_matches (company_id, statement_line_id, position)
);

ALTER TABLE reconciliation_match_reversals ENABLE ROW LEVEL SECURITY;
ALTER TABLE reconciliation_match_reversals FORCE ROW LEVEL SECURITY;
CREATE POLICY reconciliation_match_reversals_company_isolation ON reconciliation_match_reversals
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE VIEW active_reconciliation_matches WITH (security_invoker = true) AS
SELECT match.company_id, match.statement_line_id, match.position, match.journal_id,
       match.journal_version, match.journal_position, match.matched_amount_irr
FROM reconciliation_matches AS match
WHERE NOT EXISTS (
    SELECT 1 FROM reconciliation_match_reversals AS reversal
    WHERE reversal.company_id = match.company_id
      AND reversal.statement_line_id = match.statement_line_id
      AND reversal.position = match.position
);

CREATE FUNCTION didban_lock_reconciliation_match_reversal() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    original reconciliation_matches%ROWTYPE;
BEGIN
    -- Match creation and reversal serialize on the same statement and journal line.
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.reconciliation.statement:' || NEW.company_id::text || ':'
        || NEW.statement_line_id::text, 0));

    SELECT * INTO original FROM reconciliation_matches
    WHERE company_id = NEW.company_id AND statement_line_id = NEW.statement_line_id
      AND position = NEW.position;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'a reconciliation reversal requires its original match'
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.reconciliation.line:' || NEW.company_id::text || ':'
        || original.journal_id::text || ':' || original.journal_version::text
        || ':' || original.journal_position::text, 0));
    RETURN NEW;
END;
$$;

CREATE TRIGGER reconciliation_match_reversals_lock BEFORE INSERT ON reconciliation_match_reversals
    FOR EACH ROW EXECUTE FUNCTION didban_lock_reconciliation_match_reversal();

CREATE OR REPLACE FUNCTION didban_guard_reconciliation_match() RETURNS trigger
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
    FROM active_reconciliation_matches
    WHERE company_id = NEW.company_id AND statement_line_id = NEW.statement_line_id;
    IF matched_on_line + NEW.matched_amount_irr > abs(line_amount) THEN
        RAISE EXCEPTION 'reconciliation matches exceed the statement amount'
            USING ERRCODE = 'check_violation';
    END IF;

    SELECT coalesce(sum(matched_amount_irr), 0) INTO matched_on_journal_line
    FROM active_reconciliation_matches
    WHERE company_id = NEW.company_id AND journal_id = NEW.journal_id
      AND journal_version = NEW.journal_version AND journal_position = NEW.journal_position;
    IF matched_on_journal_line + NEW.matched_amount_irr > journal_line_amount THEN
        RAISE EXCEPTION 'reconciliation matches exceed the journal line amount'
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION didban_guard_bank_statement_status() RETURNS trigger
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
    FROM active_reconciliation_matches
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

CREATE CONSTRAINT TRIGGER reconciliation_match_reversals_status_guard
    AFTER INSERT ON reconciliation_match_reversals
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION didban_guard_bank_statement_status();
