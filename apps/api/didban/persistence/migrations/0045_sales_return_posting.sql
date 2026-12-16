ALTER TABLE trade_returns
    ADD COLUMN source_invoice_id uuid,
    ADD COLUMN branch_id uuid,
    ADD FOREIGN KEY (company_id, source_invoice_id)
        REFERENCES sales_invoice_receivables (company_id, invoice_id),
    ADD FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    ADD CHECK (source_invoice_id IS NULL OR direction = 'sale');

ALTER TABLE trade_return_lines
    ADD COLUMN dispatch_line_id uuid,
    ADD COLUMN stock_state varchar(12) CHECK (stock_state IN ('available', 'quarantined')),
    ADD COLUMN inspection_evidence varchar(500),
    ADD FOREIGN KEY (company_id, source_line_id, dispatch_line_id)
        REFERENCES sales_invoice_allocations (company_id, invoice_line_id, dispatch_line_id);

ALTER TABLE trade_returns ENABLE ROW LEVEL SECURITY;
ALTER TABLE trade_returns FORCE ROW LEVEL SECURITY;
CREATE POLICY trade_returns_company ON trade_returns
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE trade_return_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE trade_return_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY trade_return_lines_company ON trade_return_lines
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE journals ADD COLUMN sales_return_id uuid;
ALTER TABLE journals ADD FOREIGN KEY (company_id, sales_return_id)
    REFERENCES trade_returns (company_id, id);
ALTER TABLE journals ADD UNIQUE (company_id, sales_return_id);
ALTER TABLE journals ADD CHECK (sales_return_id IS NULL OR (
    kind = 'manual' AND request_key = 'system:sales-return:' || sales_return_id::text
));

CREATE TABLE sales_return_postings (
    company_id uuid NOT NULL,
    return_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    invoice_line_id uuid NOT NULL,
    dispatch_line_id uuid NOT NULL,
    original_movement_id uuid NOT NULL,
    original_layer_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    receivable_reduction_irr numeric NOT NULL CHECK (receivable_reduction_irr >= 0),
    customer_credit_irr numeric NOT NULL CHECK (customer_credit_irr >= 0),
    restored_cost_irr numeric NOT NULL CHECK (restored_cost_irr >= 0),
    PRIMARY KEY (company_id, return_id),
    UNIQUE (company_id, journal_id),
    FOREIGN KEY (company_id, return_id) REFERENCES trade_returns (company_id, id),
    FOREIGN KEY (company_id, invoice_id) REFERENCES sales_invoice_receivables (company_id, invoice_id),
    FOREIGN KEY (company_id, invoice_line_id, dispatch_line_id)
        REFERENCES sales_invoice_allocations (company_id, invoice_line_id, dispatch_line_id),
    FOREIGN KEY (company_id, original_movement_id, original_layer_id)
        REFERENCES inventory_layer_consumptions (company_id, movement_id, layer_id),
    FOREIGN KEY (company_id, journal_id) REFERENCES journals (company_id, id),
    CHECK (scale(receivable_reduction_irr) = 0 AND scale(customer_credit_irr) = 0
           AND scale(restored_cost_irr) = 0)
);

CREATE INDEX sales_return_postings_invoice ON sales_return_postings (company_id, invoice_id);
CREATE INDEX sales_return_postings_issue ON sales_return_postings (company_id, original_movement_id);
ALTER TABLE sales_return_postings ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_return_postings FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_return_postings_company ON sales_return_postings
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_sales_return_posting() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source_order uuid;
    original_quantity numeric;
    original_cost numeric;
    billed_quantity numeric;
    billed_value numeric;
    receivable numeric;
    returned_quantity numeric;
    already_applied numeric;
    paid numeric;
    returned_cost_quantity numeric;
    credit numeric;
BEGIN
    SELECT order_id INTO source_order FROM sales_invoice_receivables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || NEW.invoice_id::text, 0
    ));
    SELECT sale.quantity, sale.value_irr, billed.quantity, billed.cleared_irr, invoice.amount_irr
    INTO original_quantity, original_cost, billed_quantity, billed_value, receivable
    FROM inventory_layer_consumptions AS sale
    JOIN inventory_movements AS issue ON issue.company_id = sale.company_id AND issue.id = sale.movement_id
    JOIN sales_invoice_allocations AS billed
      ON billed.company_id = issue.company_id AND billed.dispatch_line_id = issue.source_line_id
    JOIN sales_invoice_receivables AS invoice
      ON invoice.company_id = billed.company_id AND invoice.invoice_id = billed.invoice_id
    JOIN trade_returns AS returned
      ON returned.company_id = invoice.company_id AND returned.source_invoice_id = invoice.invoice_id
    JOIN trade_return_lines AS line
      ON line.company_id = returned.company_id AND line.return_id = returned.id AND line.position = 1
    JOIN journals AS entry ON entry.company_id = returned.company_id AND entry.sales_return_id = returned.id
    WHERE sale.company_id = NEW.company_id AND sale.movement_id = NEW.original_movement_id
      AND sale.layer_id = NEW.original_layer_id AND issue.movement_kind = 'sales_issue'
      AND billed.invoice_id = NEW.invoice_id AND billed.invoice_line_id = NEW.invoice_line_id
      AND billed.dispatch_line_id = NEW.dispatch_line_id AND returned.id = NEW.return_id
      AND line.source_line_id = NEW.invoice_line_id AND line.dispatch_line_id = NEW.dispatch_line_id
      AND line.quantity = NEW.quantity AND line.item_id = issue.item_id
      AND entry.id = NEW.journal_id AND entry.posted_at IS NOT NULL;
    IF original_quantity IS NULL THEN
        RAISE EXCEPTION 'return posting must match its invoice, original issue and final journal'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(quantity), 0) INTO returned_quantity FROM sales_return_postings
    WHERE company_id = NEW.company_id AND invoice_line_id = NEW.invoice_line_id
      AND dispatch_line_id = NEW.dispatch_line_id;
    SELECT coalesce(sum(quantity), 0) INTO returned_cost_quantity FROM sales_return_postings
    WHERE company_id = NEW.company_id AND original_movement_id = NEW.original_movement_id
      AND original_layer_id = NEW.original_layer_id;
    SELECT coalesce(sum(receivable_reduction_irr), 0) INTO already_applied FROM sales_return_postings
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    SELECT coalesce(sum(amount_irr), 0) INTO paid FROM settlement_allocations
    WHERE company_id = NEW.company_id AND sales_invoice_id = NEW.invoice_id;
    credit := div(2 * billed_value * (returned_quantity + NEW.quantity) + billed_quantity,
                  2 * billed_quantity)
              - div(2 * billed_value * returned_quantity + billed_quantity, 2 * billed_quantity);
    IF returned_quantity + NEW.quantity > billed_quantity
        OR returned_cost_quantity + NEW.quantity > original_quantity
        OR NEW.receivable_reduction_irr <> least(credit, greatest(0, receivable - paid - already_applied))
        OR NEW.customer_credit_irr <> credit - NEW.receivable_reduction_irr
        OR NEW.restored_cost_irr <>
            div(2 * original_cost * (returned_cost_quantity + NEW.quantity) + original_quantity,
                2 * original_quantity)
            - div(2 * original_cost * returned_cost_quantity + original_quantity, 2 * original_quantity)
    THEN
        RAISE EXCEPTION 'sales return exceeds or misstates the remaining invoice or cost evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_return_postings_guard BEFORE INSERT ON sales_return_postings
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_return_posting();

CREATE OR REPLACE FUNCTION didban_guard_moved_inventory_layer() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM inventory_movements AS inbound
        JOIN sales_return_postings AS posting
          ON posting.company_id = inbound.company_id AND posting.return_id = inbound.source_document_id
          AND posting.journal_id = inbound.journal_id
        JOIN inventory_cost_layers AS prior
          ON prior.company_id = posting.company_id AND prior.id = posting.original_layer_id
        WHERE inbound.company_id = NEW.company_id AND inbound.id = NEW.movement_id
          AND inbound.movement_kind = 'sales_return'
          AND inbound.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND inbound.lot_id IS NOT DISTINCT FROM NEW.lot_id AND inbound.stock_state = NEW.stock_state
          AND NEW.origin_layer_id = prior.id AND NEW.fifo_root_layer_id = coalesce(prior.fifo_root_layer_id, prior.id)
          AND NEW.received_on = inbound.document_date AND NEW.quantity = posting.quantity
          AND NEW.value_irr = posting.restored_cost_irr
    ) THEN
        RETURN NEW;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM inventory_movements AS inbound
        JOIN inventory_layer_consumptions AS issue
          ON issue.company_id = inbound.company_id AND issue.movement_id = inbound.counterpart_movement_id
          AND issue.layer_id = NEW.origin_layer_id
        JOIN inventory_cost_layers AS prior ON prior.company_id = issue.company_id AND prior.id = issue.layer_id
        WHERE inbound.company_id = NEW.company_id AND inbound.id = NEW.movement_id
          AND inbound.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND inbound.lot_id IS NOT DISTINCT FROM NEW.lot_id AND inbound.stock_state = NEW.stock_state
          AND NEW.fifo_root_layer_id = coalesce(prior.fifo_root_layer_id, prior.id)
          AND NEW.received_on = prior.received_on AND NEW.quantity = issue.quantity
          AND NEW.value_irr = issue.value_irr - coalesce((
              SELECT sum(value_irr) FROM inventory_landed_cost_consumptions
              WHERE company_id = issue.company_id AND movement_id = issue.movement_id
                AND layer_id = issue.layer_id
          ), 0)
    ) THEN
        RAISE EXCEPTION 'a moved layer must preserve its outgoing quantity, value and FIFO origin'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION didban_require_sales_return_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM sales_return_postings AS posting
        JOIN trade_returns AS returned
          ON returned.company_id = posting.company_id AND returned.id = posting.return_id
        JOIN trade_return_lines AS accepted
          ON accepted.company_id = returned.company_id AND accepted.return_id = returned.id
          AND accepted.position = 1
        JOIN inventory_movements AS movement
          ON movement.company_id = posting.company_id AND movement.source_document_id = posting.return_id
          AND movement.movement_kind = 'sales_return' AND movement.journal_id = posting.journal_id
        JOIN inventory_cost_layers AS layer
          ON layer.company_id = movement.company_id AND layer.movement_id = movement.id
        WHERE posting.company_id = NEW.company_id AND posting.journal_id = NEW.id
          AND returned.status = 'posted' AND layer.origin_layer_id = posting.original_layer_id
          AND movement.source_line_id = returned.id AND movement.warehouse_id = returned.warehouse_id
          AND movement.branch_id IS NOT DISTINCT FROM returned.branch_id
          AND movement.document_date = returned.document_date AND movement.stock_state = accepted.stock_state
          AND movement.item_id = accepted.item_id
          AND movement.quantity = posting.quantity AND movement.value_irr = posting.restored_cost_irr
          AND layer.quantity = posting.quantity AND layer.value_irr = posting.restored_cost_irr
    ) THEN
        RAISE EXCEPTION 'a posted return journal requires its receivable and stock effects'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_sales_return_effects AFTER UPDATE ON journals
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.sales_return_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_sales_return_effects();

CREATE FUNCTION didban_guard_settlement_after_return() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF (
        SELECT invoice.amount_irr FROM sales_invoice_receivables AS invoice
        WHERE invoice.company_id = NEW.company_id AND invoice.invoice_id = NEW.sales_invoice_id
    ) < NEW.amount_irr + coalesce((
        SELECT sum(amount_irr) FROM settlement_allocations
        WHERE company_id = NEW.company_id AND sales_invoice_id = NEW.sales_invoice_id
    ), 0) + coalesce((
        SELECT sum(receivable_reduction_irr) FROM sales_return_postings
        WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id
    ), 0) THEN
        RAISE EXCEPTION 'settlement allocation exceeds the balance after sales returns'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

-- The existing source guard runs first and acquires the invoice allocation lock.
CREATE TRIGGER settlement_allocations_verify_return_balance BEFORE INSERT ON settlement_allocations
    FOR EACH ROW WHEN (NEW.sales_invoice_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_settlement_after_return();
