-- Transfers between the company's own cash boxes and bank accounts (D39).
-- A transfer moves one exact IRR amount through funds in transit in two stages:
-- the dispatch journal credits the source and debits funds in transit on the
-- transfer date; the receipt journal debits the destination and credits funds in
-- transit on or after the posted dispatch date. Each stage keeps its own journal,
-- is posted only at its exact approved version, and stays within the transfer's
-- branch. Fees and differences are recorded by a separate adjustment.

CREATE TABLE treasury_transfers (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    transfer_date date NOT NULL,
    branch_id uuid,
    source_kind varchar(20) NOT NULL CHECK (source_kind IN ('cash_box', 'bank_account')),
    source_id uuid NOT NULL,
    destination_kind varchar(20) NOT NULL
        CHECK (destination_kind IN ('cash_box', 'bank_account')),
    destination_id uuid NOT NULL,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest varchar(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (source_id <> destination_id),
    UNIQUE (company_id, id),
    UNIQUE (company_id, request_key),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, source_id, source_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, destination_id, destination_kind)
        REFERENCES master_data_records (company_id, id, kind)
);

CREATE INDEX treasury_transfers_listing
    ON treasury_transfers (company_id, transfer_date DESC, created_at DESC, id DESC);

ALTER TABLE journals ADD COLUMN treasury_dispatch_id uuid;
ALTER TABLE journals ADD COLUMN treasury_receipt_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_treasury_dispatch_source
    FOREIGN KEY (company_id, treasury_dispatch_id) REFERENCES treasury_transfers (company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_treasury_receipt_source
    FOREIGN KEY (company_id, treasury_receipt_id) REFERENCES treasury_transfers (company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_treasury_dispatch
    UNIQUE (company_id, treasury_dispatch_id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_treasury_receipt
    UNIQUE (company_id, treasury_receipt_id);
ALTER TABLE journals ADD CONSTRAINT journals_treasury_request_identity CHECK (
    (treasury_dispatch_id IS NULL AND treasury_receipt_id IS NULL)
    OR (
        kind = 'manual' AND source_id IS NULL AND purchase_receipt_id IS NULL
        AND purchase_invoice_id IS NULL AND sales_dispatch_id IS NULL
        AND sales_invoice_id IS NULL AND settlement_id IS NULL AND purchase_cost_id IS NULL
        AND (treasury_dispatch_id IS NULL) <> (treasury_receipt_id IS NULL)
        AND request_key = CASE
            WHEN treasury_dispatch_id IS NOT NULL
                THEN 'system:treasury:dispatch:' || treasury_dispatch_id::text
            ELSE 'system:treasury:receipt:' || treasury_receipt_id::text
        END
    )
);

CREATE TABLE treasury_postings (
    company_id uuid NOT NULL,
    transfer_id uuid NOT NULL,
    stage varchar(8) NOT NULL CHECK (stage IN ('dispatch', 'receipt')),
    journal_id uuid NOT NULL REFERENCES journals (id),
    posting_date date NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, transfer_id, stage),
    UNIQUE (company_id, journal_id),
    FOREIGN KEY (company_id, transfer_id) REFERENCES treasury_transfers (company_id, id)
);

ALTER TABLE treasury_transfers ENABLE ROW LEVEL SECURITY;
ALTER TABLE treasury_transfers FORCE ROW LEVEL SECURITY;
CREATE POLICY treasury_transfers_company_isolation ON treasury_transfers
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE treasury_postings ENABLE ROW LEVEL SECURITY;
ALTER TABLE treasury_postings FORCE ROW LEVEL SECURITY;
CREATE POLICY treasury_postings_company_isolation ON treasury_postings
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

-- A stage record requires that stage's posted journal in the transfer's branch.
-- Dispatch is dated on the transfer date; receipt follows a posted dispatch and is
-- dated on or after it.
CREATE FUNCTION didban_guard_treasury_posting() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    transfer_day date;
    transfer_branch uuid;
    journal_day date;
    dispatch_day date;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.treasury.transfer:' || NEW.company_id::text || ':' || NEW.transfer_id::text, 0
    ));
    SELECT transfer.transfer_date, transfer.branch_id, revision.document_date
    INTO transfer_day, transfer_branch, journal_day
    FROM treasury_transfers AS transfer
    JOIN journals AS journal
      ON journal.company_id = transfer.company_id AND journal.id = NEW.journal_id
    JOIN journal_versions AS revision
      ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
      AND revision.version = journal.current_version
    WHERE transfer.company_id = NEW.company_id AND transfer.id = NEW.transfer_id
      AND journal.posted_at IS NOT NULL
      AND revision.branch_id IS NOT DISTINCT FROM transfer.branch_id
      AND CASE NEW.stage
            WHEN 'dispatch' THEN journal.treasury_dispatch_id = transfer.id
            ELSE journal.treasury_receipt_id = transfer.id
          END;

    IF journal_day IS NULL OR journal_day IS DISTINCT FROM NEW.posting_date THEN
        RAISE EXCEPTION 'a treasury stage requires its posted journal in the transfer branch'
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.stage = 'dispatch' THEN
        IF journal_day <> transfer_day THEN
            RAISE EXCEPTION 'a treasury dispatch is dated on the transfer date'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        SELECT posting_date INTO dispatch_day FROM treasury_postings
        WHERE company_id = NEW.company_id AND transfer_id = NEW.transfer_id
          AND stage = 'dispatch';
        IF dispatch_day IS NULL OR journal_day < dispatch_day THEN
            RAISE EXCEPTION 'a treasury receipt follows its posted dispatch'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER treasury_postings_source_guard BEFORE INSERT ON treasury_postings
    FOR EACH ROW EXECUTE FUNCTION didban_guard_treasury_posting();

-- A posted treasury journal carries its stage record and balances at the exact amount.
CREATE FUNCTION didban_require_treasury_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    linked uuid := coalesce(NEW.treasury_dispatch_id, NEW.treasury_receipt_id);
    linked_stage varchar(8) := CASE
        WHEN NEW.treasury_dispatch_id IS NOT NULL THEN 'dispatch' ELSE 'receipt'
    END;
    transfer_amount numeric;
    debit_amount numeric;
    credit_amount numeric;
BEGIN
    SELECT transfer.amount_irr INTO transfer_amount
    FROM treasury_transfers AS transfer
    JOIN treasury_postings AS posting
      ON posting.company_id = transfer.company_id AND posting.transfer_id = transfer.id
    WHERE transfer.company_id = NEW.company_id AND transfer.id = linked
      AND posting.stage = linked_stage AND posting.journal_id = NEW.id;
    SELECT sum(amount_irr) FILTER (WHERE side = 'debit'), sum(amount_irr) FILTER (WHERE side = 'credit')
    INTO debit_amount, credit_amount
    FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
        AND version = NEW.current_version AND NOT is_replacement;

    IF transfer_amount IS NULL
        OR transfer_amount IS DISTINCT FROM debit_amount
        OR transfer_amount IS DISTINCT FROM credit_amount
    THEN
        RAISE EXCEPTION 'a posted treasury journal requires its exact stage effects'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_treasury_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (
        OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL
        AND (NEW.treasury_dispatch_id IS NOT NULL OR NEW.treasury_receipt_id IS NOT NULL)
    )
    EXECUTE FUNCTION didban_require_treasury_effects();
