-- Reviewed disposition of linked acquisition costs on supplier return.
ALTER TABLE purchase_return_postings ADD COLUMN linked_freight_expense_irr numeric NOT NULL DEFAULT 0
    CHECK (linked_freight_expense_irr >= 0 AND scale(linked_freight_expense_irr) = 0);
ALTER TABLE purchase_return_postings ADD COLUMN linked_freight_claim_irr numeric NOT NULL DEFAULT 0
    CHECK (linked_freight_claim_irr >= 0 AND scale(linked_freight_claim_irr) = 0);
ALTER TABLE purchase_return_postings ADD COLUMN price_difference_irr numeric NOT NULL DEFAULT 0
    CHECK (scale(price_difference_irr) = 0);
ALTER TABLE purchase_return_postings DROP CONSTRAINT purchase_return_postings_amount_matches;
ALTER TABLE purchase_return_postings ADD CONSTRAINT purchase_return_postings_amount_matches CHECK (
    scale(payable_reduction_irr) = 0 AND scale(supplier_claim_irr) = 0 AND scale(inventory_cost_irr) = 0
    AND inventory_cost_irr - vat_cost_reallocation_irr - landed_expense_irr - landed_claim_irr
        - linked_freight_expense_irr - linked_freight_claim_irr - price_difference_irr + vat_irr
        = payable_reduction_irr + supplier_claim_irr
);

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
    root_id uuid;
    root_quantity numeric;
    root_value numeric;
    op jsonb;
    linked_source boolean;
    actual numeric;
BEGIN
    SELECT order_id INTO source_order FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || NEW.invoice_id::text, 0
    ));
    SELECT billed.quantity, billed.cleared_irr, invoice.amount_irr, invoice.journal_id, root.id, root.quantity, root.value_irr
    INTO billed_quantity, billed_value, payable, invoice_journal, root_id, root_quantity, root_value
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
    op := return_revision.operation;
    WITH RECURSIVE ancestry AS (
        SELECT id, origin_layer_id FROM inventory_cost_layers WHERE company_id = NEW.company_id AND id = NEW.original_layer_id
        UNION
        SELECT layer.id, layer.origin_layer_id FROM inventory_cost_layers layer JOIN ancestry ON ancestry.origin_layer_id = layer.id
        WHERE layer.company_id = NEW.company_id
    ) SELECT EXISTS (
        SELECT 1 FROM inventory_layer_adjustments adjustment JOIN ancestry ON ancestry.id = adjustment.layer_id
        WHERE adjustment.company_id = NEW.company_id AND adjustment.source_kind IN ('purchase_linked_cost', 'purchase_advance_application')
          AND adjustment.remaining_share_irr <> 0
    ) INTO linked_source;
    IF linked_source THEN
        IF nullif(trim(op->>'linked_evidence'), '') IS NULL
          OR (op->>'linked_freight_expense_irr')::numeric IS DISTINCT FROM NEW.linked_freight_expense_irr
          OR (op->>'linked_freight_claim_irr')::numeric IS DISTINCT FROM NEW.linked_freight_claim_irr
          OR (op->>'price_difference_irr')::numeric IS DISTINCT FROM NEW.price_difference_irr
        THEN RAISE EXCEPTION 'linked purchase return disposition must match reviewed evidence' USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.linked_freight_expense_irr <> 0 THEN
            SELECT coalesce(sum(amount_irr), 0) INTO actual FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.journal_id AND version = return_revision.version
              AND side = 'debit' AND account_id::text = op->>'landed_expense_account_id';
            IF actual <> NEW.landed_expense_irr + NEW.linked_freight_expense_irr THEN
                RAISE EXCEPTION 'linked purchase return freight expense must match journal' USING ERRCODE = 'check_violation';
            END IF;
        END IF;
        IF NEW.linked_freight_claim_irr <> 0 THEN
            SELECT coalesce(sum(amount_irr), 0) INTO actual FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.journal_id AND version = return_revision.version
              AND side = 'debit' AND account_id::text = op->>'landed_claim_account_id'
              AND (detail1_id::text = op->>'landed_claim_counterparty_id' OR detail2_id::text = op->>'landed_claim_counterparty_id');
            IF actual <> NEW.landed_claim_irr + NEW.linked_freight_claim_irr THEN
                RAISE EXCEPTION 'linked purchase return freight claim must match journal' USING ERRCODE = 'check_violation';
            END IF;
        END IF;
        IF NEW.price_difference_irr <> 0 THEN
            SELECT coalesce(sum(CASE WHEN side = 'debit' THEN amount_irr ELSE -amount_irr END), 0) INTO actual
            FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.journal_id
              AND version = return_revision.version AND account_id::text = op->>'price_difference_account_id';
            IF actual <> NEW.price_difference_irr THEN
                RAISE EXCEPTION 'linked purchase return price difference must match journal' USING ERRCODE = 'check_violation';
            END IF;
        END IF;
    ELSIF NEW.linked_freight_expense_irr <> 0 OR NEW.linked_freight_claim_irr <> 0 OR NEW.price_difference_irr <> 0 THEN
        RAISE EXCEPTION 'linked purchase return disposition requires acquisition adjustment evidence' USING ERRCODE = 'check_violation';
    END IF;
    costs := op -> 'purchase_costs';
    IF NEW.vat_cost_reallocation_irr <> 0 THEN
        IF (CASE WHEN NEW.original_layer_id = root_id AND NOT linked_source THEN credit IS DISTINCT FROM didban_purchase_return_base_fifo(
               NEW.company_id, NEW.original_layer_id, NEW.quantity) ELSE billed_value * root_quantity <> root_value * billed_quantity END)
           OR (return_revision.operation ->> 'vat_cost_reallocation_irr')::numeric
               IS DISTINCT FROM NEW.vat_cost_reallocation_irr
           OR jsonb_typeof(costs) IS DISTINCT FROM 'array' OR jsonb_array_length(costs) <> 1
           OR (costs -> 0 ->> 'layer_id')::uuid IS DISTINCT FROM root_id
           OR (costs -> 0 ->> 'amount_irr')::numeric IS DISTINCT FROM NEW.vat_cost_reallocation_irr
           OR jsonb_typeof(costs -> 0 -> 'route') IS DISTINCT FROM 'array'
        THEN
            RAISE EXCEPTION 'a supplier return tax correction must match its original receipt and credit'
                USING ERRCODE = 'check_violation';
        END IF;
        PERFORM didban_verify_purchase_cost_lines(
            NEW.company_id, NEW.journal_id, return_revision.version, return_revision.document_date,
            costs, NEW.quantity, NEW.inventory_cost_irr - NEW.landed_expense_irr - NEW.landed_claim_irr, NEW.original_layer_id
        );
    ELSIF costs IS NOT NULL THEN
        RAISE EXCEPTION 'a supplier return without a tax difference has no cost reallocation'
            USING ERRCODE = 'check_violation';
    END IF;
    credit := credit + capitalized_tax;
    IF returned_quantity + NEW.quantity > billed_quantity
        OR NEW.payable_reduction_irr <> least(credit + vat_reversal, greatest(0, payable - paid - already_applied))
        OR NEW.supplier_claim_irr <> credit + vat_reversal - NEW.payable_reduction_irr
        OR NEW.inventory_cost_irr - NEW.vat_cost_reallocation_irr - NEW.landed_expense_irr - NEW.landed_claim_irr - NEW.linked_freight_expense_irr - NEW.linked_freight_claim_irr - NEW.price_difference_irr <> credit
        OR NEW.vat_irr <> vat_reversal
    THEN
        RAISE EXCEPTION 'purchase return exceeds or misstates the remaining invoice or its stock cost'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;


