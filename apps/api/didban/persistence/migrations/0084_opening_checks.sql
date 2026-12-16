ALTER TABLE treasury_checks
    ADD COLUMN opening_journal_id uuid,
    ADD COLUMN opening_version integer,
    ADD COLUMN opening_position integer,
    ADD COLUMN opening_is_replacement boolean GENERATED ALWAYS AS (false) STORED,
    ADD CONSTRAINT treasury_check_opening_source FOREIGN KEY (
        company_id, opening_journal_id, opening_version, opening_is_replacement, opening_position
    ) REFERENCES journal_lines (company_id, journal_id, version, is_replacement, position),
    ADD CONSTRAINT treasury_check_opening_complete
        CHECK (num_nonnulls(opening_journal_id, opening_version, opening_position) IN (0, 3));

CREATE INDEX treasury_check_opening_line
    ON treasury_checks (company_id, opening_journal_id, opening_position)
    WHERE opening_journal_id IS NOT NULL;

CREATE OR REPLACE FUNCTION didban_guard_check_settlement() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source settlements%ROWTYPE;
    instrument treasury_checks%ROWTYPE;
BEGIN
    SELECT * INTO source FROM settlements
    WHERE company_id = NEW.company_id AND id = NEW.settlement_id;
    IF source.treasury_check_id IS NULL THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.treasury.check:' || NEW.company_id::text || ':' || source.treasury_check_id::text, 0
    ));
    SELECT * INTO instrument FROM treasury_checks
    WHERE company_id = NEW.company_id AND id = source.treasury_check_id;
    IF NOT FOUND OR instrument.opening_journal_id IS NOT NULL
        OR source.direction <> instrument.direction
        OR source.counterparty_id <> instrument.counterparty_id
        OR source.branch_id IS DISTINCT FROM instrument.branch_id
        OR source.amount_irr <> instrument.amount_irr
        OR source.settlement_date < instrument.instrument_date
        OR coalesce(source.currency_code, 'IRR') <> 'IRR'
        OR EXISTS (
            SELECT 1 FROM treasury_check_cancellations
            WHERE company_id = NEW.company_id AND check_id = instrument.id
        )
        OR EXISTS (
            SELECT 1 FROM settlement_postings AS prior
            JOIN settlements AS settled
              ON settled.company_id = prior.company_id AND settled.id = prior.settlement_id
            WHERE settled.company_id = NEW.company_id AND settled.treasury_check_id = instrument.id
        )
    THEN
        RAISE EXCEPTION 'check settlement requires one unused check and its exact obligation'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION didban_guard_check_bank_stage() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source treasury_documents%ROWTYPE;
    instrument treasury_checks%ROWTYPE;
    settled_on date;
    presented_on date;
    presented_bank text;
    cleared boolean;
BEGIN
    SELECT * INTO source FROM treasury_documents
    WHERE company_id = NEW.company_id AND id = NEW.treasury_document_id
      AND kind IN ('check_presentment', 'check_clearance');
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.treasury.check:' || NEW.company_id::text || ':' || source.scope_id::text, 0
    ));
    SELECT * INTO instrument FROM treasury_checks
    WHERE company_id = NEW.company_id AND id = source.scope_id;
    SELECT settlement.settlement_date INTO settled_on FROM settlements AS settlement
    JOIN settlement_postings AS posting
      ON posting.company_id = settlement.company_id AND posting.settlement_id = settlement.id
    WHERE settlement.company_id = NEW.company_id AND settlement.treasury_check_id = source.scope_id
      AND NOT EXISTS (
          SELECT 1 FROM journals AS reversal
          WHERE reversal.company_id = posting.company_id AND reversal.reverses_id = posting.journal_id
            AND reversal.posted_at IS NOT NULL
      );
    IF instrument.opening_journal_id IS NOT NULL THEN
        SELECT revision.document_date INTO settled_on FROM journals AS opening
        JOIN journal_versions AS revision ON revision.company_id = opening.company_id
          AND revision.journal_id = opening.id AND revision.version = instrument.opening_version
        WHERE opening.company_id = instrument.company_id AND opening.id = instrument.opening_journal_id
          AND opening.posted_at IS NOT NULL AND revision.is_opening
          AND NOT EXISTS (
              SELECT 1 FROM journals AS reversal
              WHERE reversal.company_id = opening.company_id AND reversal.reverses_id = opening.id
                AND reversal.posted_at IS NOT NULL
          );
    END IF;
    SELECT max(document.document_date) FILTER (WHERE document.kind = 'check_presentment'),
           max(document.payload->>'instrument_id') FILTER (WHERE document.kind = 'check_presentment'),
           coalesce(bool_or(document.kind = 'check_clearance'), false)
    INTO presented_on, presented_bank, cleared
    FROM treasury_documents AS document
    JOIN journals AS entry
      ON entry.company_id = document.company_id AND entry.treasury_document_id = document.id
    WHERE document.company_id = NEW.company_id AND document.scope_id = source.scope_id
      AND document.kind IN ('check_presentment', 'check_clearance') AND entry.posted_at IS NOT NULL
      AND NOT EXISTS (
          SELECT 1 FROM journals AS reversal
          WHERE reversal.company_id = entry.company_id AND reversal.reverses_id = entry.id
            AND reversal.posted_at IS NOT NULL
      );
    IF settled_on IS NULL OR source.document_date < settled_on OR cleared
        OR source.branch_id IS DISTINCT FROM instrument.branch_id
        OR (source.payload->>'amount_irr')::numeric IS DISTINCT FROM instrument.amount_irr
        OR (source.kind = 'check_presentment' AND (
            instrument.direction <> 'receipt' OR presented_on IS NOT NULL
        ))
        OR (presented_on IS NOT NULL AND (
            source.document_date < presented_on
            OR source.payload->>'instrument_id' IS DISTINCT FROM presented_bank
        ))
        OR (instrument.direction = 'payment' AND NOT EXISTS (
            SELECT 1 FROM treasury_checkbooks AS book
            WHERE book.company_id = instrument.company_id AND book.id = instrument.checkbook_id
              AND book.bank_account_id::text = source.payload->>'instrument_id'
        ))
    THEN
        RAISE EXCEPTION 'bank stage requires effective check evidence and its exact workflow'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
