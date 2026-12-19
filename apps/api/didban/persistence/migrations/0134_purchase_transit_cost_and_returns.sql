-- Preserve the separate landed-cost account across delivery; accept returned physically received FIFO layers.
CREATE OR REPLACE FUNCTION didban_require_purchase_transit_arrival() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb; moves integer; debit_total numeric; credit_total numeric;
BEGIN
    SELECT operation INTO op FROM journal_versions WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version;
    IF op->>'workflow' IS DISTINCT FROM 'purchase_transit_arrival' THEN RETURN NULL; END IF;
    SELECT count(*) INTO moves FROM inventory_movements WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND source_kind = 'purchase_transit_arrival';
    SELECT coalesce(sum(amount_irr) FILTER (WHERE side = 'debit' AND account_id::text = op->>'inventory_account_id'), 0),
        coalesce(sum(amount_irr) FILTER (WHERE side = 'credit' AND account_id::text = op->>'transit_account_id'), 0)
        INTO debit_total, credit_total FROM journal_lines WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version AND NOT is_replacement;
    IF moves <> 2 OR debit_total <= 0 OR debit_total <> credit_total
        OR debit_total <> coalesce((op->>'reclassified_irr')::numeric, (op->>'value_irr')::numeric)
    THEN RAISE EXCEPTION 'purchase arrival journal requires matching stock and inventory reclassification' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION didban_guard_purchase_return_posting() RETURNS trigger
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
    invoice_journal uuid;
    vat_reversal numeric;
    capitalized_tax numeric;
    return_revision journal_versions%ROWTYPE;
    costs jsonb;
BEGIN
    SELECT order_id INTO source_order FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || NEW.invoice_id::text, 0
    ));
    SELECT billed.quantity, billed.cleared_irr, invoice.amount_irr, invoice.journal_id
    INTO billed_quantity, billed_value, payable, invoice_journal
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
    JOIN inventory_cost_layers AS root
      ON root.company_id = original.company_id AND root.movement_id = original.id
    JOIN inventory_cost_layers AS layer ON layer.company_id = root.company_id
      AND (layer.id = root.id OR (layer.fifo_root_layer_id = root.id
        AND layer.accounting_movement_id IS NOT NULL AND layer.warehouse_id = original.warehouse_id
        AND layer.branch_id IS NOT DISTINCT FROM original.branch_id))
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
    IF didban_has_later_settlement_effect(NEW.company_id, NEW.invoice_id, (
        SELECT document_date FROM trade_returns WHERE company_id = NEW.company_id AND id = NEW.return_id
    )) THEN
        RAISE EXCEPTION 'return precedes a later settlement or its reversal'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(amount_irr), 0) INTO paid FROM settlement_allocation_timeline
    WHERE company_id = NEW.company_id AND purchase_invoice_id = NEW.invoice_id AND reversal_date IS NULL;
    credit := div(2 * billed_value * (returned_quantity + NEW.quantity) + billed_quantity,
                  2 * billed_quantity)
              - div(2 * billed_value * returned_quantity + billed_quantity, 2 * billed_quantity);
    vat_reversal := didban_require_return_vat(
        NEW.company_id, invoice_journal, NEW.journal_id, NEW.invoice_line_id, NEW.quantity, true
    );
    capitalized_tax := didban_returned_capitalized_vat(
        NEW.company_id, invoice_journal, NEW.invoice_line_id, NEW.receipt_line_id,
        billed_quantity, returned_quantity, NEW.quantity
    );
    SELECT revision.* INTO STRICT return_revision
    FROM journals AS journal JOIN journal_versions AS revision ON revision.company_id = journal.company_id
        AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id;
    costs := return_revision.operation -> 'purchase_costs';
    IF NEW.vat_cost_reallocation_irr <> 0 THEN
        IF credit IS DISTINCT FROM didban_purchase_return_base_fifo(
               NEW.company_id, NEW.original_layer_id, NEW.quantity)
           OR (return_revision.operation ->> 'vat_cost_reallocation_irr')::numeric
               IS DISTINCT FROM NEW.vat_cost_reallocation_irr
           OR jsonb_typeof(costs) IS DISTINCT FROM 'array' OR jsonb_array_length(costs) <> 1
           OR (costs -> 0 ->> 'layer_id')::uuid IS DISTINCT FROM NEW.original_layer_id
           OR (costs -> 0 ->> 'amount_irr')::numeric IS DISTINCT FROM NEW.vat_cost_reallocation_irr
           OR jsonb_typeof(costs -> 0 -> 'route') IS DISTINCT FROM 'array'
        THEN
            RAISE EXCEPTION 'a supplier return tax correction must match its original receipt and credit'
                USING ERRCODE = 'check_violation';
        END IF;
        PERFORM didban_verify_purchase_cost_lines(
            NEW.company_id, NEW.journal_id, return_revision.version, return_revision.document_date,
            costs, NEW.quantity, NEW.inventory_cost_irr - NEW.landed_expense_irr - NEW.landed_claim_irr
        );
    ELSIF costs IS NOT NULL THEN
        RAISE EXCEPTION 'a supplier return without a tax difference has no cost reallocation'
            USING ERRCODE = 'check_violation';
    END IF;
    credit := credit + capitalized_tax;
    IF returned_quantity + NEW.quantity > billed_quantity
        OR NEW.payable_reduction_irr <> least(credit + vat_reversal, greatest(0, payable - paid - already_applied))
        OR NEW.supplier_claim_irr <> credit + vat_reversal - NEW.payable_reduction_irr
        OR NEW.inventory_cost_irr - NEW.vat_cost_reallocation_irr - NEW.landed_expense_irr - NEW.landed_claim_irr <> credit
        OR NEW.vat_irr <> vat_reversal
    THEN
        RAISE EXCEPTION 'purchase return exceeds or misstates the remaining invoice or its stock cost'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

