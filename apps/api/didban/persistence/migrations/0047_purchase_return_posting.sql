ALTER TABLE trade_returns ADD COLUMN source_purchase_invoice_id uuid;
ALTER TABLE trade_returns ADD FOREIGN KEY (company_id, source_purchase_invoice_id)
    REFERENCES purchase_invoice_payables (company_id, invoice_id);
ALTER TABLE trade_returns ADD CHECK (source_purchase_invoice_id IS NULL OR direction = 'purchase');

ALTER TABLE trade_return_lines ADD COLUMN receipt_line_id uuid;
ALTER TABLE trade_return_lines ADD FOREIGN KEY (company_id, source_line_id, receipt_line_id)
    REFERENCES purchase_invoice_allocations (company_id, invoice_line_id, receipt_line_id);

ALTER TABLE journals ADD COLUMN purchase_return_id uuid;
ALTER TABLE journals ADD FOREIGN KEY (company_id, purchase_return_id)
    REFERENCES trade_returns (company_id, id);
ALTER TABLE journals ADD UNIQUE (company_id, purchase_return_id);
ALTER TABLE journals ADD CHECK (purchase_return_id IS NULL OR (
    kind = 'manual' AND request_key = 'system:purchase-return:' || purchase_return_id::text
));

CREATE TABLE purchase_return_postings (
    company_id uuid NOT NULL,
    return_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    invoice_line_id uuid NOT NULL,
    receipt_line_id uuid NOT NULL,
    original_layer_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    payable_reduction_irr numeric NOT NULL CHECK (payable_reduction_irr >= 0),
    supplier_claim_irr numeric NOT NULL CHECK (supplier_claim_irr >= 0),
    inventory_cost_irr numeric NOT NULL CHECK (inventory_cost_irr > 0),
    PRIMARY KEY (company_id, return_id),
    UNIQUE (company_id, journal_id),
    FOREIGN KEY (company_id, return_id) REFERENCES trade_returns (company_id, id),
    FOREIGN KEY (company_id, invoice_id) REFERENCES purchase_invoice_payables (company_id, invoice_id),
    FOREIGN KEY (company_id, invoice_line_id, receipt_line_id)
        REFERENCES purchase_invoice_allocations (company_id, invoice_line_id, receipt_line_id),
    FOREIGN KEY (company_id, original_layer_id) REFERENCES inventory_cost_layers (company_id, id),
    FOREIGN KEY (company_id, journal_id) REFERENCES journals (company_id, id),
    CHECK (scale(payable_reduction_irr) = 0 AND scale(supplier_claim_irr) = 0
           AND scale(inventory_cost_irr) = 0
           AND inventory_cost_irr = payable_reduction_irr + supplier_claim_irr)
);

CREATE INDEX purchase_return_postings_invoice ON purchase_return_postings (company_id, invoice_id);
ALTER TABLE purchase_return_postings ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_return_postings FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_return_postings_company ON purchase_return_postings
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_purchase_return_posting() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source_order uuid;
    billed_quantity numeric;
    billed_value numeric;
    payable numeric;
    returned_quantity numeric;
    already_applied numeric;
    paid numeric;
    credit numeric;
BEGIN
    SELECT order_id INTO source_order FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || NEW.invoice_id::text, 0
    ));
    SELECT billed.quantity, billed.cleared_irr, invoice.amount_irr
    INTO billed_quantity, billed_value, payable
    FROM purchase_invoice_allocations AS billed
    JOIN purchase_invoice_payables AS invoice
      ON invoice.company_id = billed.company_id AND invoice.invoice_id = billed.invoice_id
    JOIN trade_returns AS returned
      ON returned.company_id = invoice.company_id AND returned.source_purchase_invoice_id = invoice.invoice_id
    JOIN trade_return_lines AS line
      ON line.company_id = returned.company_id AND line.return_id = returned.id AND line.position = 1
    JOIN purchase_receipt_layers AS receipt
      ON receipt.company_id = billed.company_id AND receipt.receipt_line_id = billed.receipt_line_id
    JOIN inventory_movements AS original
      ON original.company_id = receipt.company_id AND original.source_line_id = receipt.receipt_line_id
      AND original.movement_kind = 'purchase_receipt' AND original.journal_id = receipt.journal_id
    JOIN inventory_cost_layers AS layer
      ON layer.company_id = original.company_id AND layer.movement_id = original.id
    JOIN journals AS entry
      ON entry.company_id = returned.company_id AND entry.purchase_return_id = returned.id
    WHERE billed.company_id = NEW.company_id AND billed.invoice_id = NEW.invoice_id
      AND billed.invoice_line_id = NEW.invoice_line_id AND billed.receipt_line_id = NEW.receipt_line_id
      AND returned.id = NEW.return_id AND returned.direction = 'purchase'
      AND line.source_line_id = NEW.invoice_line_id AND line.receipt_line_id = NEW.receipt_line_id
      AND line.quantity = NEW.quantity AND line.item_id = original.item_id
      AND returned.warehouse_id = original.warehouse_id
      AND returned.branch_id IS NOT DISTINCT FROM original.branch_id
      AND layer.id = NEW.original_layer_id AND entry.id = NEW.journal_id AND entry.posted_at IS NOT NULL;
    IF billed_quantity IS NULL THEN
        RAISE EXCEPTION 'purchase return must match its posted invoice, receipt layer and final journal'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(quantity), 0) INTO returned_quantity FROM purchase_return_postings
    WHERE company_id = NEW.company_id AND invoice_line_id = NEW.invoice_line_id
      AND receipt_line_id = NEW.receipt_line_id;
    SELECT coalesce(sum(payable_reduction_irr), 0) INTO already_applied FROM purchase_return_postings
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    SELECT coalesce(sum(amount_irr), 0) INTO paid FROM settlement_allocations
    WHERE company_id = NEW.company_id AND purchase_invoice_id = NEW.invoice_id;
    credit := div(2 * billed_value * (returned_quantity + NEW.quantity) + billed_quantity,
                  2 * billed_quantity)
              - div(2 * billed_value * returned_quantity + billed_quantity, 2 * billed_quantity);
    IF returned_quantity + NEW.quantity > billed_quantity
        OR NEW.payable_reduction_irr <> least(credit, greatest(0, payable - paid - already_applied))
        OR NEW.supplier_claim_irr <> credit - NEW.payable_reduction_irr
        OR NEW.inventory_cost_irr <> credit
    THEN
        RAISE EXCEPTION 'purchase return exceeds or misstates the remaining invoice or its stock cost'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_return_postings_guard BEFORE INSERT ON purchase_return_postings
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_return_posting();

CREATE FUNCTION didban_require_purchase_return_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM purchase_return_postings AS posting
        JOIN trade_returns AS returned
          ON returned.company_id = posting.company_id AND returned.id = posting.return_id
        JOIN trade_return_lines AS accepted
          ON accepted.company_id = returned.company_id AND accepted.return_id = returned.id
          AND accepted.position = 1
        JOIN inventory_movements AS movement
          ON movement.company_id = posting.company_id AND movement.source_document_id = posting.return_id
          AND movement.movement_kind = 'purchase_return' AND movement.journal_id = posting.journal_id
        JOIN inventory_layer_consumptions AS used
          ON used.company_id = movement.company_id AND used.movement_id = movement.id
        WHERE posting.company_id = NEW.company_id AND posting.journal_id = NEW.id
          AND returned.status = 'posted' AND used.layer_id = posting.original_layer_id
          AND movement.source_line_id = returned.id AND movement.warehouse_id = returned.warehouse_id
          AND movement.branch_id IS NOT DISTINCT FROM returned.branch_id
          AND movement.document_date = returned.document_date AND movement.stock_state = 'available'
          AND movement.item_id = accepted.item_id
          AND movement.quantity = posting.quantity AND movement.value_irr = posting.inventory_cost_irr
          AND used.quantity = posting.quantity AND used.value_irr = posting.inventory_cost_irr
          AND NOT EXISTS (
              SELECT 1 FROM inventory_layer_consumptions AS other
              WHERE other.company_id = movement.company_id AND other.movement_id = movement.id
                AND other.layer_id <> used.layer_id
          )
    ) THEN
        RAISE EXCEPTION 'a posted purchase return journal requires its payable and stock effects'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_purchase_return_effects AFTER UPDATE ON journals
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.purchase_return_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_purchase_return_effects();

CREATE FUNCTION didban_guard_payment_after_purchase_return() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF (
        SELECT invoice.amount_irr FROM purchase_invoice_payables AS invoice
        WHERE invoice.company_id = NEW.company_id AND invoice.invoice_id = NEW.purchase_invoice_id
    ) < NEW.amount_irr + coalesce((
        SELECT sum(amount_irr) FROM settlement_allocations
        WHERE company_id = NEW.company_id AND purchase_invoice_id = NEW.purchase_invoice_id
    ), 0) + coalesce((
        SELECT sum(payable_reduction_irr) FROM purchase_return_postings
        WHERE company_id = NEW.company_id AND invoice_id = NEW.purchase_invoice_id
    ), 0) THEN
        RAISE EXCEPTION 'payment allocation exceeds the balance after purchase returns'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

-- The existing source guard runs first and acquires the invoice allocation lock.
CREATE TRIGGER settlement_allocations_verify_purchase_return_balance BEFORE INSERT ON settlement_allocations
    FOR EACH ROW WHEN (NEW.purchase_invoice_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_payment_after_purchase_return();
