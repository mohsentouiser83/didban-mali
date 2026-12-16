CREATE FUNCTION didban_guard_journal_currency_confirmation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    revision journal_versions%ROWTYPE;
    origin journal_versions%ROWTYPE;
    original_approval jsonb;
    rate currency_rates%ROWTYPE;
    confirmation jsonb := NEW.approval->'currency_confirmation';
BEGIN
    SELECT * INTO STRICT revision FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;

    IF NEW.reverses_id IS NOT NULL THEN
        SELECT source.* INTO STRICT origin
        FROM journals AS journal
        JOIN journal_versions AS source
          ON source.company_id = journal.company_id AND source.journal_id = journal.id
          AND source.version = journal.current_version
        WHERE journal.company_id = NEW.company_id AND journal.id = NEW.reverses_id;
        IF (revision.currency_code, revision.rate_effective_date, revision.rate_version,
            revision.rate_irr, revision.rate_source, revision.original_currency_amount)
          IS DISTINCT FROM
           (origin.currency_code, origin.rate_effective_date, origin.rate_version,
            origin.rate_irr, origin.rate_source, origin.original_currency_amount)
        THEN
            RAISE EXCEPTION 'a reversal keeps the original journal currency evidence'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;

    IF revision.currency_code IS NULL THEN
        IF EXISTS (
            SELECT 1 FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version AND currency_code IS NOT NULL
        ) THEN
            RAISE EXCEPTION 'foreign journal lines require a journal currency'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    IF EXISTS (
        SELECT 1 FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
          AND version = NEW.current_version
          AND (is_replacement OR currency_code IS DISTINCT FROM revision.currency_code
               OR amount_currency * revision.rate_irr IS DISTINCT FROM amount_irr)
    ) OR revision.original_currency_amount IS DISTINCT FROM (
        SELECT sum(amount_currency) FROM journal_lines
        WHERE company_id = NEW.company_id AND journal_id = NEW.id
          AND version = NEW.current_version
    ) THEN
        RAISE EXCEPTION 'journal lines must match their exact original amount and currency rate'
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.reverses_id IS NOT NULL THEN
        SELECT approval->'currency_confirmation' INTO STRICT original_approval FROM journals
        WHERE company_id = NEW.company_id AND id = NEW.reverses_id;
        IF original_approval IS DISTINCT FROM confirmation THEN
            RAISE EXCEPTION 'the journal reversal must retain the original rate confirmation'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    SELECT * INTO rate FROM currency_rates
    WHERE company_id = NEW.company_id AND currency_code = revision.currency_code
      AND effective_date = revision.rate_effective_date AND version = revision.rate_version;
    IF rate.currency_code IS NULL OR rate.effective_date > revision.document_date
        OR rate.rate_irr IS DISTINCT FROM revision.rate_irr
        OR rate.source IS DISTINCT FROM revision.rate_source
        OR ((rate.effective_date < revision.document_date OR rate.is_manual) AND NOT EXISTS (
            SELECT 1 FROM currency_rate_confirmations AS approved
            WHERE approved.company_id = NEW.company_id AND approved.currency_code = rate.currency_code
              AND approved.target_date = revision.document_date
              AND approved.rate_effective_date = rate.effective_date
              AND approved.rate_version = rate.version AND approved.rate_irr = rate.rate_irr
              AND approved.source = rate.source
              AND approved.id::text = confirmation->>'rate_confirmation_id'
              AND approved.confirmed_by::text = confirmation->>'rate_confirmed_by'
              AND approved.confirmed_at = (confirmation->>'rate_confirmed_at')::timestamptz
        ))
    THEN
        RAISE EXCEPTION 'a foreign journal requires the applicable confirmed rate version'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_currency_confirmation
    BEFORE UPDATE OF posted_at ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
    EXECUTE FUNCTION didban_guard_journal_currency_confirmation();
