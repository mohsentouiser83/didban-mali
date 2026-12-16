-- A settlement's approved reversal ends its allocations on the reversal date.
CREATE VIEW settlement_allocation_timeline WITH (security_invoker = true) AS
SELECT allocation.company_id, allocation.settlement_id, allocation.sales_invoice_id,
       allocation.purchase_invoice_id, allocation.amount_irr, settled.settlement_date,
       revision.document_date AS reversal_date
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
  AND revision.version = reversal.current_version;

CREATE FUNCTION didban_has_later_settlement_effect(company uuid, invoice uuid, event_date date)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM settlement_allocation_timeline
        WHERE company_id = company
          AND (sales_invoice_id = invoice OR purchase_invoice_id = invoice)
          AND (settlement_date > event_date OR reversal_date > event_date)
    );
$$;

CREATE FUNCTION didban_guard_settlement_reversal() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    original settlements%ROWTYPE;
    original_version integer;
    reversal_date date;
    target uuid;
BEGIN
    SELECT settled.* INTO original
    FROM journals AS entry
    JOIN settlements AS settled
      ON settled.company_id = entry.company_id AND settled.id = entry.settlement_id
    WHERE entry.company_id = NEW.company_id AND entry.id = NEW.reverses_id;
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;
    IF original.instrument_kind <> 'cash_box'
        OR coalesce(original.currency_code, 'IRR') <> 'IRR'
        OR NEW.request_key NOT LIKE 'system:settlement:reverse:' || NEW.reverses_id::text || ':%'
    THEN
        RAISE EXCEPTION 'use the dedicated reversal for a rial cash-box settlement'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT entry.current_version INTO original_version
    FROM journals AS entry
    JOIN settlement_postings AS posting
      ON posting.company_id = entry.company_id AND posting.journal_id = entry.id
    WHERE entry.company_id = NEW.company_id AND entry.id = NEW.reverses_id
      AND entry.posted_at IS NOT NULL;
    SELECT revision.document_date INTO reversal_date
    FROM journal_versions AS revision
    WHERE revision.company_id = NEW.company_id AND revision.journal_id = NEW.id
      AND revision.version = NEW.current_version
      AND revision.branch_id IS NOT DISTINCT FROM original.branch_id
      AND revision.correction_reason IS NOT NULL;
    IF original_version IS NULL OR reversal_date IS NULL OR reversal_date < original.settlement_date
    THEN
        RAISE EXCEPTION 'settlement reversal requires the posted original and a valid date'
            USING ERRCODE = 'check_violation';
    END IF;

    FOR target IN
        SELECT coalesce(sales_invoice_id, purchase_invoice_id) AS invoice_id
        FROM settlement_allocations
        WHERE company_id = original.company_id AND settlement_id = original.id
        ORDER BY invoice_id
    LOOP
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.settlement.invoice:' || original.company_id::text || ':' || target::text, 0
        ));
        IF EXISTS (
            SELECT 1 FROM trade_returns
            WHERE company_id = original.company_id AND status = 'posted'
              AND (source_invoice_id = target OR source_purchase_invoice_id = target)
              AND document_date >= original.settlement_date
        ) THEN
            RAISE EXCEPTION 'a posted return depends on the original settlement'
                USING ERRCODE = 'check_violation';
        END IF;
    END LOOP;

    IF EXISTS (
        WITH expected AS (
            SELECT position, account_id, CASE side WHEN 'debit' THEN 'credit' ELSE 'debit' END AS side,
                   amount_irr, detail1_id, detail2_id, project_id, cost_center_id, sales_channel_id
            FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.reverses_id
              AND version = original_version AND NOT is_replacement
        ), actual AS (
            SELECT position, account_id, side, amount_irr, detail1_id, detail2_id,
                   project_id, cost_center_id, sales_channel_id
            FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version AND NOT is_replacement
        )
        (SELECT * FROM expected EXCEPT ALL SELECT * FROM actual)
        UNION ALL
        (SELECT * FROM actual EXCEPT ALL SELECT * FROM expected)
    ) OR EXISTS (
        SELECT 1 FROM journal_lines
        WHERE company_id = NEW.company_id AND journal_id = NEW.id
          AND version = NEW.current_version AND is_replacement
    ) THEN
        RAISE EXCEPTION 'settlement reversal must exactly offset the original journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_guard_settlement_reversal BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.reverses_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_settlement_reversal();

-- Apply the same allocation timeline to settlements and merchandise returns.
DROP TRIGGER settlement_allocations_verify_return_balance ON settlement_allocations;
DROP TRIGGER settlement_allocations_verify_purchase_return_balance ON settlement_allocations;
DROP FUNCTION didban_guard_settlement_after_return();
DROP FUNCTION didban_guard_payment_after_purchase_return();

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

CREATE OR REPLACE FUNCTION didban_guard_sales_return_posting() RETURNS trigger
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
    IF didban_has_later_settlement_effect(NEW.company_id, NEW.invoice_id, (
        SELECT document_date FROM trade_returns WHERE company_id = NEW.company_id AND id = NEW.return_id
    )) THEN
        RAISE EXCEPTION 'return precedes a later settlement or its reversal'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(amount_irr), 0) INTO paid FROM settlement_allocation_timeline
    WHERE company_id = NEW.company_id AND sales_invoice_id = NEW.invoice_id AND reversal_date IS NULL;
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
