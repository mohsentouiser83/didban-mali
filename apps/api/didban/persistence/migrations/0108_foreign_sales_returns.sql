ALTER TABLE sales_return_postings
    ADD COLUMN original_amount numeric,
    ADD COLUMN original_sale_value_irr numeric,
    ADD CONSTRAINT sales_return_original_currency CHECK (
        num_nonnulls(original_amount, original_sale_value_irr) = 0
        OR (num_nonnulls(original_amount, original_sale_value_irr) = 2
            AND original_amount > 0 AND original_amount < 1e20 AND scale(original_amount) <= 10
            AND original_sale_value_irr > 0 AND scale(original_sale_value_irr) = 0
            AND customer_credit_irr = 0)
    );

CREATE OR REPLACE FUNCTION didban_has_later_settlement_effect(company uuid, invoice uuid, event_date date)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM settlement_allocation_timeline
        WHERE company_id = company
          AND (sales_invoice_id = invoice OR purchase_invoice_id = invoice)
          AND (settlement_date > event_date OR reversal_date > event_date)
    ) OR EXISTS (
        SELECT 1 FROM sales_return_postings AS posting
        JOIN trade_returns AS returned
          ON returned.company_id = posting.company_id AND returned.id = posting.return_id
        WHERE posting.company_id = company AND posting.invoice_id = invoice
          AND posting.original_amount IS NOT NULL AND returned.document_date > event_date
    );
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
    invoice_rate numeric;
    active_rate numeric;
    last_revaluation date;
    revaluation_delta numeric;
    return_date date;
    expected_reduction numeric;
    expected_customer_credit numeric;
BEGIN
    SELECT order_id INTO source_order FROM sales_invoice_receivables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || NEW.invoice_id::text, 0
    ));
    SELECT sale.quantity, sale.value_irr, billed.quantity, billed.net_irr, invoice.amount_irr,
           invoice.carrying_rate_irr, returned.document_date
    INTO original_quantity, original_cost, billed_quantity, billed_value, receivable,
         invoice_rate, return_date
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
    IF invoice_rate IS NULL THEN
        IF NEW.original_amount IS NOT NULL THEN
            RAISE EXCEPTION 'a rial return does not carry an original currency amount'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_reduction := least(credit, greatest(0, receivable - paid - already_applied));
        expected_customer_credit := credit - expected_reduction;
    ELSE
        SELECT rate_irr, revalued_on, sum(delta_irr) OVER ()
        INTO active_rate, last_revaluation, revaluation_delta
        FROM fx_invoice_carrying_timeline
        WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id AND reversal_date IS NULL
        ORDER BY revalued_on DESC, journal_id DESC LIMIT 1;
        active_rate := coalesce(active_rate, invoice_rate);
        IF last_revaluation >= return_date
            OR NEW.original_amount * invoice_rate IS DISTINCT FROM credit
            OR NEW.original_sale_value_irr IS DISTINCT FROM credit
            OR NEW.original_amount IS NULL
            OR NEW.original_amount * active_rate > receivable
                + coalesce(revaluation_delta, 0) - paid - already_applied
        THEN
            RAISE EXCEPTION 'a foreign return requires the matching open original and carrying amounts'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_reduction := NEW.original_amount * active_rate;
        expected_customer_credit := 0;
    END IF;
    IF returned_quantity + NEW.quantity > billed_quantity
        OR returned_cost_quantity + NEW.quantity > original_quantity
        OR NEW.receivable_reduction_irr <> expected_reduction
        OR NEW.customer_credit_irr <> expected_customer_credit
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

CREATE OR REPLACE FUNCTION didban_guard_fx_settlement_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source settlements%ROWTYPE;
    invoice_currency text;
    invoice_original numeric;
    invoice_value numeric;
    carrying_rate numeric;
    allocated_original numeric;
    allocated_irr numeric;
    returned_original numeric;
    returned_irr numeric;
    target uuid := coalesce(NEW.sales_invoice_id, NEW.purchase_invoice_id, NEW.opening_invoice_id);
    direction_sign integer;
    latest_rate numeric;
    latest_date date;
    revaluation_delta numeric;
BEGIN
    SELECT * INTO STRICT source FROM settlements
    WHERE company_id = NEW.company_id AND id = NEW.settlement_id;
    IF NEW.opening_invoice_id IS NOT NULL THEN
        SELECT currency_code, original_amount, amount_irr, carrying_rate_irr
        INTO invoice_currency, invoice_original, invoice_value, carrying_rate
        FROM opening_invoices WHERE company_id = NEW.company_id AND id = target;
    ELSIF NEW.sales_invoice_id IS NOT NULL THEN
        SELECT currency_code, original_amount, amount_irr, carrying_rate_irr
        INTO invoice_currency, invoice_original, invoice_value, carrying_rate
        FROM sales_invoice_receivables WHERE company_id = NEW.company_id AND invoice_id = target;
    ELSE
        SELECT currency_code, original_amount, amount_irr, carrying_rate_irr
        INTO invoice_currency, invoice_original, invoice_value, carrying_rate
        FROM purchase_invoice_payables WHERE company_id = NEW.company_id AND invoice_id = target;
    END IF;
    IF coalesce(source.currency_code, 'IRR') <> coalesce(invoice_currency, 'IRR') THEN
        RAISE EXCEPTION 'a settlement allocation must use the invoice currency'
            USING ERRCODE = 'check_violation';
    END IF;
    IF source.currency_code IS NULL THEN
        IF NEW.original_amount IS NOT NULL OR NEW.carrying_rate_irr IS NOT NULL
            OR NEW.settlement_rate_irr IS NOT NULL OR NEW.exchange_difference_irr IS NOT NULL
        THEN
            RAISE EXCEPTION 'foreign allocation evidence requires a foreign settlement'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    -- The preceding source guard holds the invoice allocation lock.
    SELECT coalesce(sum(original_amount), 0), coalesce(sum(amount_irr), 0)
    INTO allocated_original, allocated_irr
    FROM settlement_allocation_timeline
    WHERE company_id = NEW.company_id AND reversal_date IS NULL
      AND (sales_invoice_id = target OR purchase_invoice_id = target);

    SELECT effect.rate_irr, effect.revalued_on, sum(effect.delta_irr) OVER ()
    INTO latest_rate, latest_date, revaluation_delta
    FROM fx_invoice_carrying_timeline AS effect
    WHERE effect.company_id = NEW.company_id AND effect.invoice_id = target
      AND effect.reversal_date IS NULL
    ORDER BY effect.revalued_on DESC, effect.journal_id DESC LIMIT 1;
    IF latest_date >= source.settlement_date THEN
        RAISE EXCEPTION 'a foreign settlement must follow the latest posted revaluation'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(posting.original_amount), 0), coalesce(sum(posting.receivable_reduction_irr), 0)
    INTO returned_original, returned_irr
    FROM sales_return_postings AS posting
    WHERE posting.company_id = NEW.company_id AND posting.invoice_id = NEW.sales_invoice_id;
    IF didban_has_later_settlement_effect(NEW.company_id, target, source.settlement_date) THEN
        RAISE EXCEPTION 'a foreign settlement cannot predate later settlement or return effects'
            USING ERRCODE = 'check_violation';
    END IF;
    carrying_rate := coalesce(latest_rate, carrying_rate);
    invoice_value := invoice_value + coalesce(revaluation_delta, 0);
    direction_sign := CASE source.direction WHEN 'receipt' THEN 1 ELSE -1 END;
    IF NEW.original_amount IS NULL OR NEW.original_amount <= 0
        OR invoice_original IS NULL OR carrying_rate IS NULL
        OR NEW.carrying_rate_irr IS DISTINCT FROM carrying_rate
        OR NEW.settlement_rate_irr IS DISTINCT FROM source.settlement_rate_irr
        OR invoice_value - allocated_irr - returned_irr
           <> (invoice_original - allocated_original - returned_original) * carrying_rate
        OR NEW.original_amount + allocated_original + returned_original > invoice_original
        OR NEW.amount_irr <> NEW.original_amount * carrying_rate
        OR NEW.exchange_difference_irr IS DISTINCT FROM direction_sign *
            (NEW.original_amount * source.settlement_rate_irr - NEW.amount_irr)
        OR NEW.original_amount + (
            SELECT coalesce(sum(original_amount), 0) FROM settlement_allocations
            WHERE company_id = NEW.company_id AND settlement_id = NEW.settlement_id
        ) > source.original_amount
    THEN
        RAISE EXCEPTION 'a foreign settlement requires exact original currency and carrying evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
