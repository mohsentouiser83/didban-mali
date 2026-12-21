ALTER TABLE trade_returns ALTER COLUMN warehouse_id DROP NOT NULL;
ALTER TABLE trade_returns ADD CHECK (warehouse_id IS NOT NULL OR direction = 'purchase');
ALTER TABLE purchase_return_postings ALTER COLUMN receipt_line_id DROP NOT NULL;
ALTER TABLE purchase_return_postings ALTER COLUMN original_layer_id DROP NOT NULL;
ALTER TABLE purchase_return_postings ADD COLUMN service_cost_irr numeric NOT NULL DEFAULT 0
    CHECK (service_cost_irr >= 0 AND scale(service_cost_irr) = 0);
ALTER TABLE purchase_return_postings DROP CONSTRAINT purchase_return_postings_inventory_cost_irr_check;
ALTER TABLE purchase_return_postings ADD CHECK (
    (receipt_line_id IS NULL AND original_layer_id IS NULL AND service_cost_irr > 0 AND inventory_cost_irr = 0
        AND vat_cost_reallocation_irr = 0 AND landed_expense_irr = 0 AND landed_claim_irr = 0
        AND linked_freight_expense_irr = 0 AND linked_freight_claim_irr = 0 AND price_difference_irr = 0)
    OR (receipt_line_id IS NOT NULL AND original_layer_id IS NOT NULL AND service_cost_irr = 0 AND inventory_cost_irr > 0)
);
ALTER TABLE purchase_return_postings DROP CONSTRAINT purchase_return_postings_amount_matches;
ALTER TABLE purchase_return_postings ADD CONSTRAINT purchase_return_postings_amount_matches CHECK (
    scale(payable_reduction_irr) = 0 AND scale(supplier_claim_irr) = 0 AND scale(inventory_cost_irr) = 0
    AND inventory_cost_irr + service_cost_irr - vat_cost_reallocation_irr - landed_expense_irr - landed_claim_irr
        - linked_freight_expense_irr - linked_freight_claim_irr - price_difference_irr + vat_irr
        = payable_reduction_irr + supplier_claim_irr
);
ALTER TABLE purchase_return_postings ADD FOREIGN KEY (company_id, invoice_id, invoice_line_id)
    REFERENCES trade_document_lines (company_id, document_id, id);

CREATE FUNCTION didban_verify_service_return(posting purchase_return_postings) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    full_quantity numeric;
    full_cost numeric;
    original_journal uuid;
    original_op jsonb;
    return_op jsonb;
    return_day date;
    payable numeric;
    supplier uuid;
    earlier numeric;
    previous_credit numeric;
    paid numeric;
    net numeric;
    tax numeric;
    capitalized boolean;
    service_account uuid;
    credit numeric;
    actual numeric;
BEGIN
    SELECT source.quantity, source.quantity * source.unit_price_irr, bill.amount_irr, bill.journal_id,
        bill.supplier_id, returned.document_date, source.service_account_id
    INTO full_quantity, full_cost, payable, original_journal, supplier, return_day, service_account
    FROM purchase_invoice_payables bill
    JOIN trade_documents document ON document.company_id = bill.company_id AND document.id = bill.invoice_id
    JOIN trade_document_lines source ON source.company_id = document.company_id AND source.document_id = document.id
    JOIN trade_returns returned ON returned.company_id = bill.company_id AND returned.source_purchase_invoice_id = bill.invoice_id
    JOIN trade_return_lines accepted ON accepted.company_id = returned.company_id AND accepted.return_id = returned.id AND accepted.position = 1
    JOIN trade_order_lines ordered ON ordered.company_id = source.company_id AND ordered.id = source.order_line_id
    JOIN journals entry ON entry.company_id = returned.company_id AND entry.purchase_return_id = returned.id
    WHERE bill.company_id = posting.company_id AND bill.invoice_id = posting.invoice_id
        AND source.id = posting.invoice_line_id AND returned.id = posting.return_id
        AND accepted.source_line_id = source.id AND accepted.quantity = posting.quantity AND accepted.item_id = ordered.item_id
        AND returned.warehouse_id IS NULL AND document.warehouse_id IS NULL AND accepted.receipt_line_id IS NULL
        AND returned.branch_id IS NOT DISTINCT FROM document.branch_id AND returned.counterparty_id = bill.supplier_id
        AND returned.document_date >= document.document_date AND entry.id = posting.journal_id AND entry.posted_at IS NOT NULL;
    IF full_quantity IS NULL THEN RAISE EXCEPTION 'service return must match its original service invoice' USING ERRCODE = 'check_violation'; END IF;
    IF didban_has_later_settlement_effect(posting.company_id, posting.invoice_id, return_day)
        OR EXISTS (SELECT 1 FROM purchase_return_postings prior JOIN trade_returns returned
            ON returned.company_id = prior.company_id AND returned.id = prior.return_id
            WHERE prior.company_id = posting.company_id AND prior.invoice_id = posting.invoice_id AND returned.document_date > return_day)
    THEN RAISE EXCEPTION 'return precedes a later settlement or return' USING ERRCODE = 'check_violation'; END IF;
    SELECT coalesce(sum(quantity),0) INTO earlier FROM purchase_return_postings
        WHERE company_id = posting.company_id AND invoice_line_id = posting.invoice_line_id;
    SELECT coalesce(sum(payable_reduction_irr),0) INTO previous_credit FROM purchase_return_postings
        WHERE company_id = posting.company_id AND invoice_id = posting.invoice_id;
    SELECT coalesce(sum(amount_irr),0) INTO paid FROM settlement_allocation_timeline
        WHERE company_id = posting.company_id AND purchase_invoice_id = posting.invoice_id AND reversal_date IS NULL;
    SELECT revision.operation INTO original_op FROM journal_versions revision JOIN journals entry
        ON entry.company_id = revision.company_id AND entry.id = revision.journal_id AND entry.current_version = revision.version
        WHERE entry.company_id = posting.company_id AND entry.id = original_journal;
    SELECT revision.operation INTO return_op FROM journal_versions revision JOIN journals entry
        ON entry.company_id = revision.company_id AND entry.id = revision.journal_id AND entry.current_version = revision.version
        WHERE entry.company_id = posting.company_id AND entry.id = posting.journal_id;
    net := div(2 * full_cost * (earlier + posting.quantity) + full_quantity, 2 * full_quantity)
         - div(2 * full_cost * earlier + full_quantity, 2 * full_quantity);
    tax := didban_returned_vat(posting.company_id, original_journal, posting.invoice_line_id, posting.quantity, true);
    capitalized := coalesce(didban_purchase_vat_line_capitalized(original_op -> 'vat', posting.invoice_line_id), false);
    credit := net + tax;
    IF earlier + posting.quantity > full_quantity OR net <= 0
        OR posting.service_cost_irr <> net + (CASE WHEN capitalized THEN tax ELSE 0 END)
        OR posting.vat_irr <> (CASE WHEN capitalized THEN 0 ELSE tax END)
        OR posting.payable_reduction_irr <> least(credit, greatest(0, payable-paid-previous_credit))
        OR posting.supplier_claim_irr <> credit - posting.payable_reduction_irr
    THEN RAISE EXCEPTION 'service return exceeds or misstates its supplier credit' USING ERRCODE = 'check_violation'; END IF;
    SELECT coalesce(sum(amount_irr),0) INTO actual FROM journal_lines line JOIN journals entry
        ON entry.company_id = line.company_id AND entry.id = line.journal_id AND entry.current_version = line.version
        WHERE line.company_id = posting.company_id AND line.journal_id = posting.journal_id AND line.side = 'credit' AND line.account_id = service_account;
    IF actual <> posting.service_cost_irr THEN RAISE EXCEPTION 'service return must reverse the original service account' USING ERRCODE = 'check_violation'; END IF;
    IF NOT capitalized THEN PERFORM didban_require_return_vat(posting.company_id, original_journal, posting.journal_id, posting.invoice_line_id, posting.quantity, true); END IF;
    SELECT coalesce(sum(amount_irr),0) INTO actual FROM journal_lines line JOIN journals entry
        ON entry.company_id = line.company_id AND entry.id = line.journal_id AND entry.current_version = line.version
        WHERE line.company_id = posting.company_id AND line.journal_id = posting.journal_id AND line.side = 'debit'
            AND line.account_id::text = (original_op #>> '{account_mappings,payable,account_id}')
            AND (line.detail1_id = supplier OR line.detail2_id = supplier);
    IF actual <> posting.payable_reduction_irr THEN RAISE EXCEPTION 'service return must reduce its original supplier payable' USING ERRCODE = 'check_violation'; END IF;
    SELECT coalesce(sum(amount_irr),0) INTO actual FROM journal_lines line JOIN journals entry
        ON entry.company_id = line.company_id AND entry.id = line.journal_id AND entry.current_version = line.version
        WHERE line.company_id = posting.company_id AND line.journal_id = posting.journal_id AND line.side = 'debit'
            AND line.account_id::text = (return_op ->> 'supplier_claim_account_id')
            AND (line.detail1_id = supplier OR line.detail2_id = supplier);
    IF actual <> posting.supplier_claim_irr THEN RAISE EXCEPTION 'service return must preserve the reviewed supplier claim' USING ERRCODE = 'check_violation'; END IF;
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
    root_id uuid;
    root_quantity numeric;
    root_value numeric;
    op jsonb;
    linked_source boolean;
    actual numeric;
    expected_claim numeric;
    supplier uuid;
BEGIN
    SELECT order_id, supplier_id INTO source_order, supplier FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || NEW.invoice_id::text, 0
    ));
    IF NEW.receipt_line_id IS NULL THEN
        PERFORM didban_verify_service_return(NEW);
        RETURN NEW;
    END IF;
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
            expected_claim := NEW.landed_claim_irr + NEW.linked_freight_claim_irr;
            IF op->>'landed_claim_account_id' = op->>'supplier_claim_account_id'
               AND op->>'landed_claim_counterparty_id' = supplier::text THEN
                expected_claim := expected_claim + NEW.supplier_claim_irr;
            END IF;
            IF actual <> expected_claim THEN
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


CREATE OR REPLACE FUNCTION didban_require_purchase_return_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM trade_returns WHERE company_id = NEW.company_id AND id = NEW.purchase_return_id AND warehouse_id IS NULL) THEN
        IF NOT EXISTS (SELECT 1 FROM purchase_return_postings posting JOIN trade_returns returned
            ON returned.company_id = posting.company_id AND returned.id = posting.return_id
            WHERE posting.company_id = NEW.company_id AND posting.journal_id = NEW.id
                AND returned.status = 'posted' AND posting.service_cost_irr > 0 AND posting.return_id = NEW.purchase_return_id)
            OR EXISTS (SELECT 1 FROM inventory_movements WHERE company_id = NEW.company_id AND journal_id = NEW.id)
        THEN RAISE EXCEPTION 'a posted service return requires its supplier credit without stock effects' USING ERRCODE = 'check_violation'; END IF;
        RETURN NULL;
    END IF;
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
