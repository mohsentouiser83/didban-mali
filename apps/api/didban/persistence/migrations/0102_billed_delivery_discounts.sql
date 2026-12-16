ALTER TABLE sales_invoice_delivery_obligations
    DROP CONSTRAINT sales_invoice_delivery_obligations_amount_irr_check,
    ADD CONSTRAINT sales_delivery_obligation_net_amount
        CHECK (amount_irr >= 0 AND amount_irr < 1e26 AND scale(amount_irr) = 0),
    ADD COLUMN discount_irr numeric NOT NULL DEFAULT 0
        CHECK (discount_irr >= 0 AND discount_irr < 1e26 AND scale(discount_irr) = 0);

ALTER TABLE sales_invoice_delivery_allocations
    DROP CONSTRAINT sales_invoice_delivery_allocations_relieved_irr_check,
    ADD CONSTRAINT sales_delivery_allocation_net_amount
        CHECK (relieved_irr >= 0 AND relieved_irr < 1e26 AND scale(relieved_irr) = 0),
    ADD COLUMN discount_irr numeric NOT NULL DEFAULT 0
        CHECK (discount_irr >= 0 AND discount_irr < 1e26 AND scale(discount_irr) = 0);

CREATE VIEW sales_billed_deliveries WITH (security_invoker = true) AS
SELECT company_id, invoice_id, invoice_line_id, dispatch_line_id, quantity,
       cleared_irr - discount_irr AS net_irr
FROM sales_invoice_allocations
UNION ALL
SELECT allocation.company_id, obligation.invoice_id, allocation.invoice_line_id,
       allocation.dispatch_line_id, allocation.quantity, allocation.relieved_irr
FROM sales_invoice_delivery_allocations AS allocation
JOIN sales_invoice_delivery_obligations AS obligation
  ON obligation.company_id = allocation.company_id
  AND obligation.invoice_line_id = allocation.invoice_line_id;

ALTER TABLE trade_return_lines
    DROP CONSTRAINT trade_return_lines_company_id_source_line_id_dispatch_line_fkey;

CREATE FUNCTION didban_guard_return_line_billed_source() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.dispatch_line_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM trade_returns AS returned
        JOIN sales_billed_deliveries AS billed
          ON billed.company_id = returned.company_id AND billed.invoice_id = returned.source_invoice_id
        WHERE returned.company_id = NEW.company_id AND returned.id = NEW.return_id
          AND billed.invoice_line_id = NEW.source_line_id
          AND billed.dispatch_line_id = NEW.dispatch_line_id
    ) THEN
        RAISE EXCEPTION 'a sales return line requires an invoice allocation for its delivery'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trade_return_lines_verify_billed_source
    BEFORE INSERT OR UPDATE ON trade_return_lines
    FOR EACH ROW EXECUTE FUNCTION didban_guard_return_line_billed_source();

ALTER TABLE sales_return_postings
    DROP CONSTRAINT sales_return_postings_company_id_invoice_line_id_dispatch__fkey,
    ADD FOREIGN KEY (invoice_line_id) REFERENCES trade_document_lines (id),
    ADD FOREIGN KEY (company_id, dispatch_line_id)
        REFERENCES sales_dispatch_lines (company_id, dispatch_line_id);

CREATE OR REPLACE FUNCTION didban_guard_sales_delivery_obligation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || NEW.order_id::text, 0
    ));
    IF NOT EXISTS (
        SELECT 1 FROM sales_invoice_receivables AS receivable
        JOIN trade_document_lines AS invoiced
          ON invoiced.company_id = receivable.company_id AND invoiced.document_id = receivable.invoice_id
        JOIN trade_order_lines AS ordered
          ON ordered.company_id = invoiced.company_id AND ordered.order_id = invoiced.order_id
          AND ordered.id = invoiced.order_line_id
        WHERE receivable.company_id = NEW.company_id AND receivable.invoice_id = NEW.invoice_id
          AND receivable.billing_timing = 'before_delivery' AND receivable.order_id = NEW.order_id
          AND invoiced.id = NEW.invoice_line_id AND ordered.id = NEW.order_line_id
          AND invoiced.quantity = NEW.quantity AND invoiced.unit_price_irr = ordered.unit_price_irr
          AND NEW.amount_irr + NEW.discount_irr = invoiced.unit_price_irr * NEW.quantity
          AND NOT EXISTS (
              SELECT 1 FROM trade_document_matches AS matched
              JOIN sales_dispatch_lines AS delivered
                ON delivered.company_id = matched.company_id AND delivered.dispatch_line_id = matched.movement_line_id
              WHERE matched.company_id = invoiced.company_id AND matched.invoice_line_id = invoiced.id
          )
    ) THEN
        RAISE EXCEPTION 'a delivery obligation requires an exactly priced invoice line before delivery'
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.quantity > didban_sales_delivery_available(NEW.company_id, NEW.order_id, NEW.order_line_id)
    THEN
        RAISE EXCEPTION 'delivery obligations exceed the remaining ordered quantity'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION didban_guard_sales_delivery_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    matched_order uuid;
    dispatch_identity uuid;
    posted_journal uuid;
    posted_version integer;
    liability_account uuid;
    obligation_quantity numeric;
    delivered_quantity numeric;
    obligation_amount numeric;
    previous_quantity numeric;
    previous_relief numeric;
    ledger_relief numeric;
BEGIN
    SELECT obligation.order_id, dispatch.dispatch_id, journal.id, journal.current_version,
           obligation.account_id, obligation.quantity, delivered.quantity, obligation.amount_irr
    INTO matched_order, dispatch_identity, posted_journal, posted_version,
         liability_account, obligation_quantity, delivered_quantity, obligation_amount
    FROM sales_invoice_delivery_obligations AS obligation
    JOIN sales_invoice_receivables AS receivable
      ON receivable.company_id = obligation.company_id AND receivable.invoice_id = obligation.invoice_id
    JOIN trade_documents AS invoice
      ON invoice.company_id = obligation.company_id AND invoice.id = obligation.invoice_id
    JOIN trade_document_matches AS matched
      ON matched.company_id = obligation.company_id AND matched.invoice_line_id = obligation.invoice_line_id
    JOIN sales_dispatch_lines AS delivered
      ON delivered.company_id = matched.company_id AND delivered.dispatch_line_id = matched.movement_line_id
    JOIN sales_dispatch_postings AS dispatch
      ON dispatch.company_id = delivered.company_id AND dispatch.dispatch_id = delivered.dispatch_id
    JOIN journals AS journal
      ON journal.company_id = dispatch.company_id AND journal.id = dispatch.journal_id
      AND journal.sales_dispatch_id = dispatch.dispatch_id
    WHERE obligation.company_id = NEW.company_id AND obligation.invoice_line_id = NEW.invoice_line_id
      AND delivered.dispatch_line_id = NEW.dispatch_line_id AND journal.posted_at IS NOT NULL
      AND receivable.billing_timing = 'before_delivery' AND dispatch.order_id = obligation.order_id
      AND delivered.order_line_id = obligation.order_line_id
      AND dispatch.warehouse_id = invoice.warehouse_id
      AND dispatch.branch_id IS NOT DISTINCT FROM invoice.branch_id
      AND invoice.document_date <= dispatch.document_date AND matched.quantity = NEW.quantity
      AND (NEW.relieved_irr + NEW.discount_irr) * delivered.quantity = delivered.revenue_irr * NEW.quantity;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'delivery relief requires a matching posted obligation and exact consideration'
            USING ERRCODE = 'check_violation';
    END IF;

    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || matched_order::text, 0
    ));
    SELECT coalesce(sum(quantity), 0) INTO previous_quantity
    FROM sales_invoice_delivery_allocations
    WHERE company_id = NEW.company_id AND invoice_line_id = NEW.invoice_line_id;
    IF previous_quantity + NEW.quantity > obligation_quantity
        OR NEW.quantity + didban_sales_dispatch_allocated(NEW.company_id, NEW.dispatch_line_id) > delivered_quantity
    THEN
        RAISE EXCEPTION 'delivery allocations exceed the remaining obligation or dispatched quantity'
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.relieved_irr IS DISTINCT FROM (
        div(2 * obligation_amount * (previous_quantity + NEW.quantity) + obligation_quantity,
            2 * obligation_quantity)
        - div(2 * obligation_amount * previous_quantity + obligation_quantity,
              2 * obligation_quantity)
    ) THEN
        RAISE EXCEPTION 'delivery relief must use the cumulative net consideration'
            USING ERRCODE = 'check_violation';
    END IF;

    SELECT coalesce(sum(line.amount_irr), 0) INTO ledger_relief FROM journal_lines AS line
    WHERE line.company_id = NEW.company_id AND line.journal_id = posted_journal
      AND line.version = posted_version AND line.account_id = liability_account
      AND line.side = 'debit' AND NOT line.is_replacement;
    SELECT coalesce(sum(allocation.relieved_irr), 0) INTO previous_relief
    FROM sales_invoice_delivery_allocations AS allocation
    JOIN sales_dispatch_lines AS delivered
      ON delivered.company_id = allocation.company_id AND delivered.dispatch_line_id = allocation.dispatch_line_id
    JOIN sales_invoice_delivery_obligations AS obligation
      ON obligation.company_id = allocation.company_id AND obligation.invoice_line_id = allocation.invoice_line_id
    WHERE delivered.company_id = NEW.company_id AND delivered.dispatch_id = dispatch_identity
      AND obligation.account_id = liability_account;
    IF previous_relief + NEW.relieved_irr > ledger_relief THEN
        RAISE EXCEPTION 'delivery relief exceeds the dispatch journal debit to the obligation account'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION didban_require_sales_dispatch_delivery_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    matched_order uuid;
BEGIN
    SELECT order_id INTO matched_order FROM sales_dispatch_postings
    WHERE company_id = NEW.company_id AND dispatch_id = NEW.sales_dispatch_id AND journal_id = NEW.id;
    IF matched_order IS NULL THEN
        -- The original dispatch constraint handles missing stock and FIFO evidence.
        RETURN NULL;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || matched_order::text, 0
    ));
    IF EXISTS (
        SELECT 1 FROM sales_dispatch_lines AS delivered
        WHERE delivered.company_id = NEW.company_id AND delivered.dispatch_id = NEW.sales_dispatch_id
          AND didban_sales_delivery_available(delivered.company_id, delivered.order_id, delivered.order_line_id) < 0
    ) OR EXISTS (
        SELECT 1 FROM sales_dispatch_lines AS delivered
        JOIN trade_document_matches AS matched
          ON matched.company_id = delivered.company_id AND matched.movement_line_id = delivered.dispatch_line_id
        JOIN sales_invoice_delivery_obligations AS obligation
          ON obligation.company_id = matched.company_id AND obligation.invoice_line_id = matched.invoice_line_id
        LEFT JOIN sales_invoice_delivery_allocations AS allocation
          ON allocation.company_id = obligation.company_id AND allocation.invoice_line_id = obligation.invoice_line_id
          AND allocation.dispatch_line_id = delivered.dispatch_line_id
        WHERE delivered.company_id = NEW.company_id AND delivered.dispatch_id = NEW.sales_dispatch_id
          AND allocation.quantity IS DISTINCT FROM matched.quantity
    ) OR EXISTS (
        SELECT 1 FROM sales_dispatch_lines AS delivered
        JOIN sales_invoice_delivery_allocations AS allocation
          ON allocation.company_id = delivered.company_id AND allocation.dispatch_line_id = delivered.dispatch_line_id
        JOIN sales_invoice_delivery_obligations AS obligation
          ON obligation.company_id = allocation.company_id AND obligation.invoice_line_id = allocation.invoice_line_id
        WHERE delivered.company_id = NEW.company_id AND delivered.dispatch_id = NEW.sales_dispatch_id
        GROUP BY obligation.account_id
        HAVING sum(allocation.relieved_irr) IS DISTINCT FROM (
            SELECT coalesce(sum(line.amount_irr), 0) FROM journal_lines AS line
            WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
              AND line.version = NEW.current_version AND line.account_id = obligation.account_id
              AND line.side = 'debit' AND NOT line.is_replacement
        )
    ) THEN
        RAISE EXCEPTION 'a posted sales dispatch requires its ordered capacity and matched delivery relief'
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
    SELECT sale.quantity, sale.value_irr, billed.quantity, billed.net_irr, invoice.amount_irr
    INTO original_quantity, original_cost, billed_quantity, billed_value, receivable
    FROM inventory_layer_consumptions AS sale
    JOIN inventory_movements AS issue ON issue.company_id = sale.company_id AND issue.id = sale.movement_id
    JOIN sales_billed_deliveries AS billed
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
