ALTER TABLE treasury_transfers ADD COLUMN replaces_transfer_id uuid;
ALTER TABLE treasury_transfers
    ADD FOREIGN KEY (company_id, replaces_transfer_id) REFERENCES treasury_transfers(company_id, id),
    ADD UNIQUE (company_id, replaces_transfer_id);

CREATE TABLE treasury_transfer_reversals (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    transfer_id uuid NOT NULL,
    document_date date NOT NULL,
    reason varchar(240) NOT NULL CHECK (length(btrim(reason)) > 0),
    dispatch_reversal_id uuid NOT NULL UNIQUE REFERENCES journals(id),
    receipt_reversal_id uuid NOT NULL UNIQUE REFERENCES journals(id),
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, request_key),
    CHECK (dispatch_reversal_id <> receipt_reversal_id),
    FOREIGN KEY (company_id, transfer_id) REFERENCES treasury_transfers(company_id, id)
);

CREATE INDEX treasury_transfer_reversals_transfer
    ON treasury_transfer_reversals(company_id, transfer_id);

ALTER TABLE treasury_transfer_reversals ENABLE ROW LEVEL SECURITY;
ALTER TABLE treasury_transfer_reversals FORCE ROW LEVEL SECURITY;
CREATE POLICY treasury_transfer_reversals_company_isolation ON treasury_transfer_reversals
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

-- Both original stage journals must be reversed in the same transaction.
CREATE FUNCTION didban_require_treasury_reversal_pair() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    linked_transfer uuid;
BEGIN
    SELECT coalesce(treasury_dispatch_id, treasury_receipt_id) INTO linked_transfer
    FROM journals WHERE company_id = NEW.company_id AND id = NEW.reverses_id;
    IF linked_transfer IS NULL THEN
        RETURN NULL;
    END IF;
    IF NOT EXISTS (
        SELECT 1
        FROM treasury_transfer_reversals AS pair
        JOIN treasury_transfers AS transfer
          ON transfer.company_id = pair.company_id AND transfer.id = pair.transfer_id
        JOIN treasury_postings AS dispatch
          ON dispatch.company_id = pair.company_id AND dispatch.transfer_id = pair.transfer_id
          AND dispatch.stage = 'dispatch'
        JOIN treasury_postings AS receipt
          ON receipt.company_id = pair.company_id AND receipt.transfer_id = pair.transfer_id
          AND receipt.stage = 'receipt'
        JOIN journals AS reversed_dispatch
          ON reversed_dispatch.company_id = pair.company_id
          AND reversed_dispatch.id = pair.dispatch_reversal_id
          AND reversed_dispatch.reverses_id = dispatch.journal_id
          AND reversed_dispatch.posted_at IS NOT NULL
        JOIN journals AS reversed_receipt
          ON reversed_receipt.company_id = pair.company_id
          AND reversed_receipt.id = pair.receipt_reversal_id
          AND reversed_receipt.reverses_id = receipt.journal_id
          AND reversed_receipt.posted_at IS NOT NULL
        JOIN journal_versions AS dispatch_version
          ON dispatch_version.company_id = pair.company_id
          AND dispatch_version.journal_id = reversed_dispatch.id
          AND dispatch_version.version = reversed_dispatch.current_version
        JOIN journal_versions AS receipt_version
          ON receipt_version.company_id = pair.company_id
          AND receipt_version.journal_id = reversed_receipt.id
          AND receipt_version.version = reversed_receipt.current_version
        WHERE pair.company_id = NEW.company_id AND pair.transfer_id = linked_transfer
          AND NEW.id IN (pair.dispatch_reversal_id, pair.receipt_reversal_id)
          AND pair.document_date >= receipt.posting_date
          AND dispatch_version.document_date = pair.document_date
          AND receipt_version.document_date = pair.document_date
          AND dispatch_version.branch_id IS NOT DISTINCT FROM transfer.branch_id
          AND receipt_version.branch_id IS NOT DISTINCT FROM transfer.branch_id
    ) THEN
        RAISE EXCEPTION 'a reversed treasury transfer requires both posted stage reversals'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_treasury_reversal_pair
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (
        OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.reverses_id IS NOT NULL
    )
    EXECUTE FUNCTION didban_require_treasury_reversal_pair();
