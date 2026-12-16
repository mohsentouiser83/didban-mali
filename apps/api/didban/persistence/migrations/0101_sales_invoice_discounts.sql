ALTER TABLE sales_invoice_allocations
    ADD COLUMN discount_irr numeric NOT NULL DEFAULT 0
    CHECK (discount_irr >= 0 AND discount_irr <= cleared_irr AND scale(discount_irr) = 0);

CREATE OR REPLACE FUNCTION didban_require_sales_invoice_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    invoice_timing varchar(16);
    receivable_amount numeric;
    debit_amount numeric;
    credit_amount numeric;
    discount_amount numeric;
    discount_account uuid;
    ledger_discount numeric;
BEGIN
    SELECT billing_timing, amount_irr INTO invoice_timing, receivable_amount
    FROM sales_invoice_receivables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id AND journal_id = NEW.id;
    SELECT sum(amount_irr) FILTER (WHERE side = 'debit'), sum(amount_irr) FILTER (WHERE side = 'credit')
    INTO debit_amount, credit_amount
    FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
        AND version = NEW.current_version AND NOT is_replacement;
    SELECT coalesce(sum(discount_irr), 0) INTO discount_amount
    FROM sales_invoice_allocations
    WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id;
    IF discount_amount > 0 THEN
        SELECT (operation #>> '{account_mappings,discount,account_id}')::uuid INTO discount_account
        FROM journal_versions
        WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
        SELECT sum(line.amount_irr) INTO ledger_discount
        FROM journal_lines AS line
        JOIN chart_accounts AS account ON account.company_id = line.company_id
            AND account.id = line.account_id
        WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
            AND line.version = NEW.current_version AND NOT line.is_replacement
            AND line.account_id = discount_account AND line.side = 'debit'
            AND account.code LIKE '6%' AND account.normal_balance = 'debit';
        IF discount_amount IS DISTINCT FROM ledger_discount THEN
            RAISE EXCEPTION 'a discounted invoice must post the full approved sales discount'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF receivable_amount IS NULL
        OR receivable_amount + discount_amount IS DISTINCT FROM debit_amount
        OR receivable_amount + discount_amount IS DISTINCT FROM credit_amount
    THEN
        RAISE EXCEPTION 'a posted sales invoice requires its balanced customer receivable'
            USING ERRCODE = 'check_violation';
    END IF;

    IF invoice_timing = 'before_delivery' THEN
        IF receivable_amount IS DISTINCT FROM (
            SELECT sum(amount_irr) FROM sales_invoice_delivery_obligations
            WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id
        ) OR EXISTS (
            SELECT 1 FROM trade_document_lines AS invoiced
            LEFT JOIN sales_invoice_delivery_obligations AS obligation
              ON obligation.company_id = invoiced.company_id AND obligation.invoice_line_id = invoiced.id
            WHERE invoiced.company_id = NEW.company_id AND invoiced.document_id = NEW.sales_invoice_id
              AND obligation.quantity IS DISTINCT FROM invoiced.quantity
        ) OR EXISTS (
            SELECT 1 FROM sales_invoice_delivery_obligations AS obligation
            WHERE obligation.company_id = NEW.company_id AND obligation.invoice_id = NEW.sales_invoice_id
            GROUP BY obligation.account_id
            HAVING sum(obligation.amount_irr) IS DISTINCT FROM (
                SELECT sum(line.amount_irr) FROM journal_lines AS line
                WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
                  AND line.version = NEW.current_version AND line.account_id = obligation.account_id
                  AND line.side = 'credit' AND NOT line.is_replacement
            )
        ) THEN
            RAISE EXCEPTION 'an invoice before delivery requires its complete billed delivery obligations'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF receivable_amount IS DISTINCT FROM (
        SELECT sum(cleared_irr - discount_irr) FROM sales_invoice_allocations
        WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id
    ) OR EXISTS (
        SELECT 1 FROM trade_document_lines AS invoiced
        LEFT JOIN sales_invoice_allocations AS allocation
          ON allocation.company_id = invoiced.company_id AND allocation.invoice_line_id = invoiced.id
        WHERE invoiced.company_id = NEW.company_id AND invoiced.document_id = NEW.sales_invoice_id
        GROUP BY invoiced.id, invoiced.quantity
        HAVING sum(allocation.quantity) IS DISTINCT FROM invoiced.quantity
    ) THEN
        RAISE EXCEPTION 'an invoice after delivery requires its complete delivery allocations'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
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
    SELECT sale.quantity, sale.value_irr, billed.quantity, billed.cleared_irr - billed.discount_irr, invoice.amount_irr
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
