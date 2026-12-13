-- Customer receipts and supplier payments through a cash box or bank account (D03, D04).
-- A settlement allocates its amount to open invoices of one counterparty and keeps
-- any remainder as a customer or supplier advance. Effects are written only when
-- the exact approved journal version is posted.

CREATE TABLE settlements (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    direction varchar(8) NOT NULL CHECK (direction IN ('receipt', 'payment')),
    settlement_date date NOT NULL,
    branch_id uuid,
    counterparty_id uuid NOT NULL,
    counterparty_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    instrument_kind varchar(20) NOT NULL CHECK (instrument_kind IN ('cash_box', 'bank_account')),
    instrument_id uuid NOT NULL,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest varchar(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, direction, request_key),
    UNIQUE (company_id, id, direction, counterparty_id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, counterparty_id, counterparty_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, instrument_id, instrument_kind)
        REFERENCES master_data_records (company_id, id, kind)
);

CREATE INDEX settlements_listing
    ON settlements (company_id, direction, settlement_date DESC, created_at DESC, id DESC);
CREATE INDEX settlements_counterparty
    ON settlements (company_id, counterparty_id, settlement_date);

ALTER TABLE journals ADD COLUMN settlement_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_settlement_source
    FOREIGN KEY (company_id, settlement_id) REFERENCES settlements (company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_settlement UNIQUE (company_id, settlement_id);
ALTER TABLE journals ADD CONSTRAINT journals_settlement_identity UNIQUE (company_id, settlement_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_settlement_request_identity CHECK (
    settlement_id IS NULL OR (
        kind = 'manual' AND source_id IS NULL AND purchase_receipt_id IS NULL
        AND purchase_invoice_id IS NULL AND sales_dispatch_id IS NULL AND sales_invoice_id IS NULL
        AND request_key = 'system:settlement:' || settlement_id::text
    )
);

CREATE TABLE settlement_postings (
    company_id uuid NOT NULL,
    settlement_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    allocated_irr numeric NOT NULL CHECK (allocated_irr >= 0 AND allocated_irr < 1e24 AND scale(allocated_irr) = 0),
    advance_irr numeric NOT NULL CHECK (advance_irr >= 0 AND advance_irr < 1e24 AND scale(advance_irr) = 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, settlement_id),
    UNIQUE (company_id, journal_id),
    FOREIGN KEY (company_id, settlement_id, journal_id)
        REFERENCES journals (company_id, settlement_id, id)
);

CREATE TABLE settlement_allocations (
    company_id uuid NOT NULL,
    settlement_id uuid NOT NULL,
    position integer NOT NULL CHECK (position BETWEEN 1 AND 100),
    sales_invoice_id uuid,
    purchase_invoice_id uuid,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    PRIMARY KEY (company_id, settlement_id, position),
    CHECK ((sales_invoice_id IS NULL) <> (purchase_invoice_id IS NULL)),
    UNIQUE (company_id, settlement_id, sales_invoice_id),
    UNIQUE (company_id, settlement_id, purchase_invoice_id),
    FOREIGN KEY (company_id, settlement_id)
        REFERENCES settlement_postings (company_id, settlement_id),
    FOREIGN KEY (company_id, sales_invoice_id)
        REFERENCES sales_invoice_receivables (company_id, invoice_id),
    FOREIGN KEY (company_id, purchase_invoice_id)
        REFERENCES purchase_invoice_payables (company_id, invoice_id)
);

CREATE INDEX settlement_allocations_sales_invoice
    ON settlement_allocations (company_id, sales_invoice_id) WHERE sales_invoice_id IS NOT NULL;
CREATE INDEX settlement_allocations_purchase_invoice
    ON settlement_allocations (company_id, purchase_invoice_id) WHERE purchase_invoice_id IS NOT NULL;

ALTER TABLE settlements ENABLE ROW LEVEL SECURITY;
ALTER TABLE settlements FORCE ROW LEVEL SECURITY;
CREATE POLICY settlements_company_isolation ON settlements
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE settlement_postings ENABLE ROW LEVEL SECURITY;
ALTER TABLE settlement_postings FORCE ROW LEVEL SECURITY;
CREATE POLICY settlement_postings_company_isolation ON settlement_postings
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE settlement_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE settlement_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY settlement_allocations_company_isolation ON settlement_allocations
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

-- A posting record requires the settlement's posted journal on the settlement date and branch.
CREATE FUNCTION didban_guard_settlement_posting() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM settlements AS settlement
        JOIN journals AS journal
          ON journal.company_id = settlement.company_id AND journal.settlement_id = settlement.id
        JOIN journal_versions AS revision
          ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
          AND revision.version = journal.current_version
        WHERE settlement.company_id = NEW.company_id AND settlement.id = NEW.settlement_id
          AND journal.id = NEW.journal_id AND journal.posted_at IS NOT NULL
          AND revision.document_date = settlement.settlement_date
          AND revision.branch_id IS NOT DISTINCT FROM settlement.branch_id
          AND NEW.allocated_irr + NEW.advance_irr = settlement.amount_irr
    ) THEN
        RAISE EXCEPTION 'a settlement posting requires its posted journal and an exact split'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER settlement_postings_source_guard BEFORE INSERT ON settlement_postings
    FOR EACH ROW EXECUTE FUNCTION didban_guard_settlement_posting();

-- An allocation targets an open invoice of the same counterparty and direction,
-- dated on or before the settlement, within the invoice's remaining balance.
CREATE FUNCTION didban_guard_settlement_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    settled_direction varchar(8);
    settled_counterparty uuid;
    settled_date date;
    invoice_amount numeric;
    invoice_party uuid;
    invoice_date date;
    target uuid;
    previously_allocated numeric;
BEGIN
    SELECT settlement.direction, settlement.counterparty_id, settlement.settlement_date
    INTO settled_direction, settled_counterparty, settled_date
    FROM settlements AS settlement
    WHERE settlement.company_id = NEW.company_id AND settlement.id = NEW.settlement_id;

    IF settled_direction = 'receipt' AND NEW.sales_invoice_id IS NOT NULL THEN
        target := NEW.sales_invoice_id;
        SELECT receivable.amount_irr, receivable.customer_id, invoice.document_date
        INTO invoice_amount, invoice_party, invoice_date
        FROM sales_invoice_receivables AS receivable
        JOIN trade_documents AS invoice
          ON invoice.company_id = receivable.company_id AND invoice.id = receivable.invoice_id
        WHERE receivable.company_id = NEW.company_id AND receivable.invoice_id = target;
    ELSIF settled_direction = 'payment' AND NEW.purchase_invoice_id IS NOT NULL THEN
        target := NEW.purchase_invoice_id;
        SELECT payable.amount_irr, payable.supplier_id, invoice.document_date
        INTO invoice_amount, invoice_party, invoice_date
        FROM purchase_invoice_payables AS payable
        JOIN trade_documents AS invoice
          ON invoice.company_id = payable.company_id AND invoice.id = payable.invoice_id
        WHERE payable.company_id = NEW.company_id AND payable.invoice_id = target;
    ELSE
        RAISE EXCEPTION 'a settlement allocation must target an invoice of its direction'
            USING ERRCODE = 'check_violation';
    END IF;

    IF invoice_amount IS NULL OR invoice_party IS DISTINCT FROM settled_counterparty
        OR invoice_date > settled_date THEN
        RAISE EXCEPTION 'a settlement allocation requires a posted invoice of the same counterparty'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Use the same invoice lock as settlement preparation and posting.
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || target::text, 0
    ));
    SELECT coalesce(sum(amount_irr), 0) INTO previously_allocated
    FROM settlement_allocations
    WHERE company_id = NEW.company_id
      AND (sales_invoice_id = target OR purchase_invoice_id = target);
    IF previously_allocated + NEW.amount_irr > invoice_amount THEN
        RAISE EXCEPTION 'settlement allocations exceed the invoice balance'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER settlement_allocations_source_guard BEFORE INSERT ON settlement_allocations
    FOR EACH ROW EXECUTE FUNCTION didban_guard_settlement_allocation();

-- A posted settlement journal carries its posting record, exact allocations, and totals.
CREATE FUNCTION didban_require_settlement_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    settled_amount numeric;
    allocated numeric;
    advance numeric;
    debit_amount numeric;
    credit_amount numeric;
BEGIN
    SELECT settlement.amount_irr, posting.allocated_irr, posting.advance_irr
    INTO settled_amount, allocated, advance
    FROM settlements AS settlement
    JOIN settlement_postings AS posting
      ON posting.company_id = settlement.company_id AND posting.settlement_id = settlement.id
    WHERE settlement.company_id = NEW.company_id AND settlement.id = NEW.settlement_id
      AND posting.journal_id = NEW.id;
    SELECT sum(amount_irr) FILTER (WHERE side = 'debit'), sum(amount_irr) FILTER (WHERE side = 'credit')
    INTO debit_amount, credit_amount
    FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
        AND version = NEW.current_version AND NOT is_replacement;

    IF settled_amount IS NULL
        OR settled_amount IS DISTINCT FROM debit_amount
        OR settled_amount IS DISTINCT FROM credit_amount
        OR allocated IS DISTINCT FROM (
            SELECT coalesce(sum(amount_irr), 0) FROM settlement_allocations
            WHERE company_id = NEW.company_id AND settlement_id = NEW.settlement_id
        )
    THEN
        RAISE EXCEPTION 'a posted settlement journal requires its exact settlement effects'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_settlement_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.settlement_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_settlement_effects();
