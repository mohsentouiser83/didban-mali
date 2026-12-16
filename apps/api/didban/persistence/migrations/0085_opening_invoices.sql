CREATE TABLE opening_invoices (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    direction varchar(8) NOT NULL CHECK (direction IN ('receipt', 'payment')),
    counterparty_id uuid NOT NULL,
    counterparty_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    branch_id uuid,
    source_journal_id uuid NOT NULL,
    source_version integer NOT NULL,
    source_is_replacement boolean GENERATED ALWAYS AS (false) STORED,
    source_position integer NOT NULL,
    recognized_on date NOT NULL,
    invoice_date date NOT NULL CHECK (invoice_date <= recognized_on),
    due_date date CHECK (due_date >= invoice_date),
    invoice_reference varchar(120) NOT NULL CHECK (length(btrim(invoice_reference)) > 0),
    reference_key varchar(64) NOT NULL CHECK (reference_key ~ '^[0-9a-f]{64}$'),
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, source_journal_id, direction, counterparty_id, reference_key),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, counterparty_id, counterparty_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, source_journal_id, source_version, source_is_replacement, source_position)
        REFERENCES journal_lines (company_id, journal_id, version, is_replacement, position)
);

CREATE INDEX opening_invoices_source ON opening_invoices
    (company_id, source_journal_id, source_position);

ALTER TABLE opening_invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE opening_invoices FORCE ROW LEVEL SECURITY;
CREATE POLICY opening_invoices_company_scope ON opening_invoices
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE settlement_allocations DROP CONSTRAINT settlement_allocations_check;
ALTER TABLE settlement_allocations
    ADD COLUMN opening_invoice_id uuid,
    ADD CONSTRAINT settlement_allocation_one_target
        CHECK (num_nonnulls(sales_invoice_id, purchase_invoice_id, opening_invoice_id) = 1),
    ADD CONSTRAINT settlement_allocation_opening_invoice
        FOREIGN KEY (company_id, opening_invoice_id) REFERENCES opening_invoices (company_id, id),
    ADD CONSTRAINT settlement_allocation_opening_unique
        UNIQUE (company_id, settlement_id, opening_invoice_id);

CREATE OR REPLACE VIEW settlement_allocation_timeline WITH (security_invoker = true) AS
SELECT allocation.company_id, allocation.settlement_id,
       coalesce(allocation.sales_invoice_id,
           CASE WHEN settled.direction = 'receipt' THEN allocation.opening_invoice_id END
       ) AS sales_invoice_id,
       coalesce(allocation.purchase_invoice_id,
           CASE WHEN settled.direction = 'payment' THEN allocation.opening_invoice_id END
       ) AS purchase_invoice_id, allocation.amount_irr, settled.settlement_date,
       revision.document_date AS reversal_date, allocation.original_amount
FROM settlement_allocations AS allocation
JOIN settlements AS settled
  ON settled.company_id = allocation.company_id AND settled.id = allocation.settlement_id
JOIN settlement_postings AS posting
  ON posting.company_id = allocation.company_id AND posting.settlement_id = allocation.settlement_id
LEFT JOIN journals AS reversal
  ON reversal.company_id = posting.company_id AND reversal.reverses_id = posting.journal_id
  AND reversal.posted_at IS NOT NULL
LEFT JOIN journal_versions AS revision
  ON revision.company_id = reversal.company_id AND revision.journal_id = reversal.id
  AND revision.version = reversal.current_version
UNION ALL
SELECT company_id, settlement_id, sales_invoice_id, purchase_invoice_id, amount_irr,
       document_date, NULL::date, NULL::numeric
FROM posted_advance_applications;

CREATE OR REPLACE FUNCTION didban_guard_settlement_allocation() RETURNS trigger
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
    returned_credit numeric;
BEGIN
    SELECT settlement.direction, settlement.counterparty_id, settlement.settlement_date
    INTO settled_direction, settled_counterparty, settled_date
    FROM settlements AS settlement
    WHERE settlement.company_id = NEW.company_id AND settlement.id = NEW.settlement_id;

    IF NEW.opening_invoice_id IS NOT NULL THEN
        target := NEW.opening_invoice_id;
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.settlement.invoice:' || NEW.company_id::text || ':' || target::text, 0
        ));
        SELECT invoice.amount_irr, invoice.counterparty_id, invoice.recognized_on
        INTO invoice_amount, invoice_party, invoice_date
        FROM opening_invoices AS invoice
        JOIN settlements AS settlement ON settlement.company_id = invoice.company_id
            AND settlement.id = NEW.settlement_id
        WHERE invoice.company_id = NEW.company_id AND invoice.id = target
            AND invoice.direction = settled_direction
            AND invoice.branch_id IS NOT DISTINCT FROM settlement.branch_id
            AND settlement.currency_code IS NULL
            AND settlement.purchase_order_id IS NULL AND settlement.sales_order_id IS NULL
            AND NOT EXISTS (
                SELECT 1 FROM journals AS reversal
                WHERE reversal.company_id = invoice.company_id
                    AND reversal.reverses_id = invoice.source_journal_id
                    AND reversal.posted_at IS NOT NULL
            );
    ELSIF settled_direction = 'receipt' AND NEW.sales_invoice_id IS NOT NULL THEN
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
    IF EXISTS (
        SELECT 1 FROM settlement_allocation_timeline
        WHERE company_id = NEW.company_id
          AND (sales_invoice_id = target OR purchase_invoice_id = target)
          AND reversal_date > settled_date
    ) THEN
        RAISE EXCEPTION 'allocation date precedes an invoice settlement reversal'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(amount_irr), 0) INTO previously_allocated
    FROM settlement_allocation_timeline
    WHERE company_id = NEW.company_id AND reversal_date IS NULL
      AND (sales_invoice_id = target OR purchase_invoice_id = target);
    IF settled_direction = 'receipt' THEN
        SELECT coalesce(sum(receivable_reduction_irr), 0) INTO returned_credit
        FROM sales_return_postings WHERE company_id = NEW.company_id AND invoice_id = target;
    ELSE
        SELECT coalesce(sum(payable_reduction_irr), 0) INTO returned_credit
        FROM purchase_return_postings WHERE company_id = NEW.company_id AND invoice_id = target;
    END IF;
    IF previously_allocated + returned_credit + NEW.amount_irr > invoice_amount THEN
        RAISE EXCEPTION 'settlement allocations exceed the invoice balance'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
