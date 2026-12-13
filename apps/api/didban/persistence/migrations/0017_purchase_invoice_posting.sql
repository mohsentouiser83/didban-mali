ALTER TABLE trade_orders ADD CONSTRAINT trade_orders_supplier_identity
    UNIQUE (company_id, id, counterparty_id);
ALTER TABLE trade_documents ADD CONSTRAINT trade_documents_order_document_identity
    UNIQUE (company_id, id, order_id);
ALTER TABLE trade_document_lines ADD CONSTRAINT trade_document_lines_document_identity
    UNIQUE (company_id, document_id, id);

ALTER TABLE journals ADD COLUMN purchase_invoice_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_purchase_invoice_source
    FOREIGN KEY (company_id, purchase_invoice_id) REFERENCES trade_documents (company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_purchase_invoice
    UNIQUE (company_id, purchase_invoice_id);
ALTER TABLE journals ADD CONSTRAINT journals_purchase_invoice_identity
    UNIQUE (company_id, purchase_invoice_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_purchase_invoice_request_identity CHECK (
    purchase_invoice_id IS NULL OR (
        kind = 'manual' AND source_id IS NULL AND purchase_receipt_id IS NULL
        AND request_key = 'system:purchase-invoice:' || purchase_invoice_id::text
    )
);

CREATE TABLE purchase_invoice_payables (
    company_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    order_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    invoice_reference varchar(120) NOT NULL CHECK (length(btrim(invoice_reference)) > 0),
    reference_key varchar(64) NOT NULL CHECK (reference_key ~ '^[0-9a-f]{64}$'),
    due_date date,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e26 AND scale(amount_irr) = 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, invoice_id),
    UNIQUE (company_id, supplier_id, reference_key),
    FOREIGN KEY (company_id, invoice_id, order_id)
        REFERENCES trade_documents (company_id, id, order_id),
    FOREIGN KEY (company_id, order_id, supplier_id)
        REFERENCES trade_orders (company_id, id, counterparty_id),
    FOREIGN KEY (company_id, invoice_id, journal_id)
        REFERENCES journals (company_id, purchase_invoice_id, id)
);

CREATE TABLE purchase_invoice_allocations (
    company_id uuid NOT NULL,
    invoice_line_id uuid NOT NULL,
    receipt_line_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    cleared_irr numeric NOT NULL CHECK (cleared_irr > 0 AND cleared_irr < 1e24 AND scale(cleared_irr) = 0),
    PRIMARY KEY (company_id, invoice_line_id, receipt_line_id),
    FOREIGN KEY (company_id, invoice_id) REFERENCES purchase_invoice_payables (company_id, invoice_id),
    FOREIGN KEY (company_id, invoice_id, invoice_line_id)
        REFERENCES trade_document_lines (company_id, document_id, id),
    FOREIGN KEY (company_id, invoice_line_id, receipt_line_id)
        REFERENCES trade_document_matches (company_id, invoice_line_id, movement_line_id),
    FOREIGN KEY (company_id, receipt_line_id)
        REFERENCES purchase_receipt_layers (company_id, receipt_line_id)
);

CREATE INDEX purchase_invoice_allocations_receipts
    ON purchase_invoice_allocations (company_id, receipt_line_id);
CREATE INDEX purchase_invoice_allocations_invoice
    ON purchase_invoice_allocations (company_id, invoice_id);

ALTER TABLE purchase_invoice_payables ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_invoice_payables FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_invoice_payables_company_isolation ON purchase_invoice_payables
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE purchase_invoice_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_invoice_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_invoice_allocations_company_isolation ON purchase_invoice_allocations
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_purchase_invoice_payable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_documents AS invoice
        JOIN trade_orders AS ordered
          ON ordered.company_id = invoice.company_id AND ordered.id = invoice.order_id
        JOIN journals AS journal
          ON journal.company_id = invoice.company_id AND journal.purchase_invoice_id = invoice.id
        WHERE invoice.company_id = NEW.company_id AND invoice.id = NEW.invoice_id
          AND invoice.document_type = 'invoice' AND ordered.kind = 'purchase'
          AND journal.id = NEW.journal_id AND journal.posted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'a supplier payable requires its posted purchase invoice journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_invoice_payables_source_guard BEFORE INSERT ON purchase_invoice_payables
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_invoice_payable();

CREATE FUNCTION didban_require_purchase_invoice_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    payable_amount numeric;
BEGIN
    IF NEW.purchase_invoice_id IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT amount_irr INTO payable_amount FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.purchase_invoice_id AND journal_id = NEW.id;

    IF payable_amount IS NULL OR payable_amount IS DISTINCT FROM (
        SELECT sum(cleared_irr) FROM purchase_invoice_allocations
        WHERE company_id = NEW.company_id AND invoice_id = NEW.purchase_invoice_id
    ) OR payable_amount IS DISTINCT FROM (
        SELECT sum(amount_irr) FROM journal_lines
        WHERE company_id = NEW.company_id AND journal_id = NEW.id
          AND version = NEW.current_version AND side = 'credit' AND NOT is_replacement
    ) OR EXISTS (
        SELECT 1 FROM trade_document_lines AS line
        LEFT JOIN purchase_invoice_allocations AS allocation
          ON allocation.company_id = line.company_id AND allocation.invoice_line_id = line.id
        WHERE line.company_id = NEW.company_id AND line.document_id = NEW.purchase_invoice_id
        GROUP BY line.id, line.quantity
        HAVING sum(allocation.quantity) IS DISTINCT FROM line.quantity
    ) OR EXISTS (
        SELECT 1 FROM purchase_invoice_allocations AS allocation
        JOIN trade_document_matches AS match
          ON match.company_id = allocation.company_id
         AND match.invoice_line_id = allocation.invoice_line_id
         AND match.movement_line_id = allocation.receipt_line_id
        WHERE allocation.company_id = NEW.company_id AND allocation.invoice_id = NEW.purchase_invoice_id
          AND allocation.quantity IS DISTINCT FROM match.quantity
    ) THEN
        RAISE EXCEPTION 'a posted purchase invoice requires its payable and receipt allocations'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_purchase_invoice_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.purchase_invoice_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_purchase_invoice_effects();
