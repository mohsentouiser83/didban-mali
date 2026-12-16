CREATE TABLE treasury_channel_receipt_voids (
    company_id uuid NOT NULL,
    receipt_id uuid NOT NULL,
    channel_id uuid NOT NULL,
    reason varchar(240) NOT NULL CHECK (length(btrim(reason)) > 0),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, receipt_id),
    FOREIGN KEY (company_id, receipt_id, channel_id)
        REFERENCES treasury_channel_receipts(company_id, id, channel_id)
);
ALTER TABLE treasury_channel_receipt_voids ENABLE ROW LEVEL SECURITY;
ALTER TABLE treasury_channel_receipt_voids FORCE ROW LEVEL SECURITY;
CREATE POLICY treasury_channel_receipt_voids_company_scope ON treasury_channel_receipt_voids
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE VIEW effective_treasury_payout_allocations WITH (security_invoker = true) AS
SELECT allocation.company_id, allocation.document_id, allocation.receipt_id,
       allocation.channel_id, allocation.amount_irr, document.kind
FROM treasury_payout_allocations AS allocation
JOIN treasury_documents AS document
  ON document.company_id = allocation.company_id AND document.id = allocation.document_id
JOIN journals AS original
  ON original.company_id = allocation.company_id
  AND original.treasury_document_id = allocation.document_id
  AND original.posted_at IS NOT NULL
WHERE NOT EXISTS (
    SELECT 1 FROM journals AS reversal
    WHERE reversal.company_id = original.company_id AND reversal.reverses_id = original.id
      AND reversal.posted_at IS NOT NULL
);

CREATE FUNCTION didban_guard_treasury_channel_capacity() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    receipt_amount numeric;
    assigned numeric;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.treasury.channel:' || NEW.company_id::text || ':' || NEW.channel_id::text, 0
    ));
    SELECT amount_irr INTO receipt_amount FROM treasury_channel_receipts
    WHERE company_id = NEW.company_id AND id = NEW.receipt_id AND channel_id = NEW.channel_id;
    SELECT coalesce(sum(amount_irr), 0) INTO assigned FROM effective_treasury_payout_allocations
    WHERE company_id = NEW.company_id AND receipt_id = NEW.receipt_id;
    IF TG_TABLE_NAME = 'treasury_channel_receipt_voids' THEN
        IF assigned <> 0 THEN
            RAISE EXCEPTION 'a paid channel receipt cannot be voided'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        IF NOT EXISTS (
            SELECT 1 FROM treasury_documents AS document
            JOIN journals AS journal
              ON journal.company_id = document.company_id AND journal.treasury_document_id = document.id
            WHERE document.company_id = NEW.company_id AND document.id = NEW.document_id
              AND document.kind IN ('channel_payout', 'channel_shortage')
              AND journal.posted_at IS NOT NULL
        ) OR assigned + NEW.amount_irr > receipt_amount
            OR EXISTS (
                SELECT 1 FROM treasury_channel_receipt_voids
                WHERE company_id = NEW.company_id AND receipt_id = NEW.receipt_id
            ) THEN
            RAISE EXCEPTION 'channel payout exceeds available receipt capacity'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER treasury_payout_allocations_capacity
    BEFORE INSERT ON treasury_payout_allocations
    FOR EACH ROW EXECUTE FUNCTION didban_guard_treasury_channel_capacity();
CREATE TRIGGER treasury_channel_receipt_voids_capacity
    BEFORE INSERT ON treasury_channel_receipt_voids
    FOR EACH ROW EXECUTE FUNCTION didban_guard_treasury_channel_capacity();

CREATE FUNCTION didban_guard_treasury_channel_receipt() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM treasury_channels AS channel
        JOIN journals AS journal
          ON journal.company_id = channel.company_id AND journal.id = NEW.journal_id
        JOIN journal_versions AS revision
          ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
          AND revision.version = journal.current_version
        JOIN journal_lines AS line
          ON line.company_id = revision.company_id AND line.journal_id = revision.journal_id
          AND line.version = revision.version AND line.position = NEW.journal_position
          AND NOT line.is_replacement
        WHERE channel.company_id = NEW.company_id AND channel.id = NEW.channel_id
          AND journal.posted_at IS NOT NULL AND journal.reverses_id IS NULL
          AND revision.version = NEW.journal_version
          AND revision.document_date = NEW.receipt_date
          AND revision.branch_id IS NOT DISTINCT FROM channel.branch_id
          AND coalesce(revision.currency_code, 'IRR') = 'IRR'
          AND line.account_id = channel.clearing_account_id
          AND line.side = 'debit' AND line.amount_irr = NEW.amount_irr
          AND NOT EXISTS (
              SELECT 1 FROM journals AS reversal
              WHERE reversal.company_id = journal.company_id AND reversal.reverses_id = journal.id
                AND reversal.posted_at IS NOT NULL
          )
    ) THEN
        RAISE EXCEPTION 'channel receipt requires an exact posted clearing debit'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER treasury_channel_receipts_posted_evidence
    BEFORE INSERT ON treasury_channel_receipts
    FOR EACH ROW EXECUTE FUNCTION didban_guard_treasury_channel_receipt();
