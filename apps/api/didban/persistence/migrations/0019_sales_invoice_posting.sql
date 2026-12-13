ALTER TABLE journals ADD COLUMN sales_invoice_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_sales_invoice_source
    FOREIGN KEY (company_id, sales_invoice_id) REFERENCES trade_documents (company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_sales_invoice
    UNIQUE (company_id, sales_invoice_id);
ALTER TABLE journals ADD CONSTRAINT journals_sales_invoice_identity
    UNIQUE (company_id, sales_invoice_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_sales_invoice_request_identity CHECK (
    sales_invoice_id IS NULL OR (
        kind = 'manual' AND source_id IS NULL AND purchase_receipt_id IS NULL
        AND purchase_invoice_id IS NULL AND sales_dispatch_id IS NULL
        AND request_key = 'system:sales-invoice:' || sales_invoice_id::text
    )
);

CREATE TABLE sales_invoice_receivables (
    company_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    order_id uuid NOT NULL,
    customer_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    invoice_reference varchar(120) NOT NULL CHECK (length(btrim(invoice_reference)) > 0),
    reference_key varchar(64) NOT NULL CHECK (reference_key ~ '^[0-9a-f]{64}$'),
    due_date date,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e26 AND scale(amount_irr) = 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, invoice_id),
    UNIQUE (company_id, reference_key),
    FOREIGN KEY (company_id, invoice_id, order_id)
        REFERENCES trade_documents (company_id, id, order_id),
    FOREIGN KEY (company_id, order_id, customer_id)
        REFERENCES trade_orders (company_id, id, counterparty_id),
    FOREIGN KEY (company_id, invoice_id, journal_id)
        REFERENCES journals (company_id, sales_invoice_id, id)
);

CREATE TABLE sales_invoice_allocations (
    company_id uuid NOT NULL,
    invoice_line_id uuid NOT NULL,
    dispatch_line_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    cleared_irr numeric NOT NULL CHECK (cleared_irr > 0 AND cleared_irr < 1e26 AND scale(cleared_irr) = 0),
    PRIMARY KEY (company_id, invoice_line_id, dispatch_line_id),
    FOREIGN KEY (company_id, invoice_id)
        REFERENCES sales_invoice_receivables (company_id, invoice_id),
    FOREIGN KEY (company_id, invoice_id, invoice_line_id)
        REFERENCES trade_document_lines (company_id, document_id, id),
    FOREIGN KEY (company_id, invoice_line_id, dispatch_line_id)
        REFERENCES trade_document_matches (company_id, invoice_line_id, movement_line_id),
    FOREIGN KEY (company_id, dispatch_line_id)
        REFERENCES sales_dispatch_lines (company_id, dispatch_line_id)
);

CREATE INDEX sales_invoice_allocations_dispatch
    ON sales_invoice_allocations (company_id, dispatch_line_id);
CREATE INDEX sales_invoice_allocations_invoice
    ON sales_invoice_allocations (company_id, invoice_id);

ALTER TABLE sales_invoice_receivables ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_invoice_receivables FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_invoice_receivables_company_isolation ON sales_invoice_receivables
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE sales_invoice_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_invoice_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_invoice_allocations_company_isolation ON sales_invoice_allocations
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_sales_invoice_receivable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_documents AS invoice
        JOIN trade_orders AS ordered
          ON ordered.company_id = invoice.company_id AND ordered.id = invoice.order_id
        JOIN journals AS journal
          ON journal.company_id = invoice.company_id AND journal.sales_invoice_id = invoice.id
        JOIN journal_versions AS revision
          ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
          AND revision.version = journal.current_version
        WHERE invoice.company_id = NEW.company_id AND invoice.id = NEW.invoice_id
          AND invoice.document_type = 'invoice' AND ordered.kind = 'sale'
          AND journal.id = NEW.journal_id AND journal.posted_at IS NOT NULL
          AND revision.document_date = invoice.document_date
          AND revision.branch_id IS NOT DISTINCT FROM invoice.branch_id
    ) THEN
        RAISE EXCEPTION 'a customer receivable requires its posted sales invoice journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_invoice_receivables_source_guard BEFORE INSERT ON sales_invoice_receivables
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_invoice_receivable();

CREATE FUNCTION didban_guard_sales_invoice_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    matched_order uuid;
    delivered_quantity numeric;
    invoiced_quantity numeric;
    previously_allocated numeric;
BEGIN
    SELECT receivable.order_id, delivered.quantity, invoiced.quantity
    INTO matched_order, delivered_quantity, invoiced_quantity
    FROM sales_invoice_receivables AS receivable
    JOIN trade_documents AS invoice
      ON invoice.company_id = receivable.company_id AND invoice.id = receivable.invoice_id
    JOIN trade_document_lines AS invoiced
      ON invoiced.company_id = invoice.company_id AND invoiced.document_id = invoice.id
    JOIN trade_order_lines AS ordered
      ON ordered.company_id = invoiced.company_id AND ordered.id = invoiced.order_line_id
    JOIN trade_document_matches AS matched
      ON matched.company_id = invoiced.company_id AND matched.invoice_line_id = invoiced.id
    JOIN sales_dispatch_lines AS delivered
      ON delivered.company_id = matched.company_id AND delivered.dispatch_line_id = matched.movement_line_id
    JOIN sales_dispatch_postings AS dispatch
      ON dispatch.company_id = delivered.company_id AND dispatch.dispatch_id = delivered.dispatch_id
    JOIN journals AS dispatch_journal
      ON dispatch_journal.company_id = dispatch.company_id AND dispatch_journal.id = dispatch.journal_id
      AND dispatch_journal.sales_dispatch_id = dispatch.dispatch_id
    WHERE receivable.company_id = NEW.company_id AND receivable.invoice_id = NEW.invoice_id
      AND invoiced.id = NEW.invoice_line_id AND delivered.dispatch_line_id = NEW.dispatch_line_id
      AND dispatch_journal.posted_at IS NOT NULL AND dispatch.order_id = receivable.order_id
      AND dispatch.warehouse_id = invoice.warehouse_id
      AND dispatch.branch_id IS NOT DISTINCT FROM invoice.branch_id
      AND dispatch.document_date <= invoice.document_date
      AND matched.quantity = NEW.quantity
      AND invoiced.unit_price_irr = ordered.unit_price_irr
      AND NEW.cleared_irr = invoiced.unit_price_irr * NEW.quantity
      AND NEW.cleared_irr * delivered.quantity = delivered.revenue_irr * NEW.quantity;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'a sales invoice allocation requires a matching posted delivery and exact consideration'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Use the same order lock as document preparation and posting.
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || matched_order::text, 0
    ));
    SELECT coalesce(sum(quantity), 0) INTO previously_allocated
    FROM sales_invoice_allocations
    WHERE company_id = NEW.company_id AND dispatch_line_id = NEW.dispatch_line_id;
    IF previously_allocated + NEW.quantity > delivered_quantity THEN
        RAISE EXCEPTION 'sales invoice allocations exceed the delivered quantity'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(quantity), 0) INTO previously_allocated
    FROM sales_invoice_allocations
    WHERE company_id = NEW.company_id AND invoice_line_id = NEW.invoice_line_id;
    IF previously_allocated + NEW.quantity > invoiced_quantity THEN
        RAISE EXCEPTION 'sales invoice allocations exceed the invoiced quantity'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_invoice_allocations_source_guard BEFORE INSERT ON sales_invoice_allocations
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_invoice_allocation();

CREATE FUNCTION didban_require_sales_invoice_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    receivable_amount numeric;
    debit_amount numeric;
    credit_amount numeric;
BEGIN
    SELECT amount_irr INTO receivable_amount FROM sales_invoice_receivables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id AND journal_id = NEW.id;
    SELECT sum(amount_irr) FILTER (WHERE side = 'debit'), sum(amount_irr) FILTER (WHERE side = 'credit')
    INTO debit_amount, credit_amount
    FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
        AND version = NEW.current_version AND NOT is_replacement;

    IF receivable_amount IS NULL
        OR receivable_amount IS DISTINCT FROM debit_amount
        OR receivable_amount IS DISTINCT FROM credit_amount
        OR receivable_amount IS DISTINCT FROM (
            SELECT sum(cleared_irr) FROM sales_invoice_allocations
            WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id
        )
        OR EXISTS (
            SELECT 1 FROM trade_document_lines AS line
            LEFT JOIN sales_invoice_allocations AS allocation
              ON allocation.company_id = line.company_id AND allocation.invoice_line_id = line.id
            WHERE line.company_id = NEW.company_id AND line.document_id = NEW.sales_invoice_id
            GROUP BY line.id, line.quantity
            HAVING sum(allocation.quantity) IS DISTINCT FROM line.quantity
        )
    THEN
        RAISE EXCEPTION 'a posted sales invoice requires its receivable and delivery allocations'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_sales_invoice_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.sales_invoice_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_sales_invoice_effects();
