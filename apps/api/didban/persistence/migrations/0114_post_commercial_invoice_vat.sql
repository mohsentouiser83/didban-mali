CREATE FUNCTION didban_require_invoice_vat(
    company uuid, journal_id uuid, version integer, invoice_id uuid, direction text
) RETURNS numeric LANGUAGE plpgsql AS $$
DECLARE
    reviewed journal_versions%ROWTYPE;
    vat jsonb;
    total numeric;
    ledger_tax numeric;
    reported_tax numeric;
    matched integer;
    source_count integer;
    vat_side text := CASE direction WHEN 'purchase' THEN 'debit' ELSE 'credit' END;
    vat_role text := CASE direction WHEN 'purchase' THEN 'input_vat' ELSE 'output_vat' END;
BEGIN
    SELECT revision.* INTO STRICT reviewed FROM journal_versions AS revision
    WHERE revision.company_id = company AND revision.journal_id = didban_require_invoice_vat.journal_id
      AND revision.version = didban_require_invoice_vat.version;
    vat := reviewed.operation -> 'vat';
    IF vat IS NULL THEN
        RETURN 0;
    END IF;
    total := (vat ->> 'total_irr')::numeric;
    SELECT count(*) INTO source_count FROM trade_document_lines AS line
    WHERE line.company_id = company AND line.document_id = invoice_id;

    SELECT count(DISTINCT amount.invoice_line_id), sum(amount.amount_irr)
    INTO matched, reported_tax
    FROM jsonb_to_recordset(vat -> 'lines') AS amount(
        invoice_line_id uuid, rule_id uuid, rule_version integer, rate_percent numeric,
        treatment text, basis_irr numeric, amount_irr numeric
    )
    JOIN trade_document_lines AS line ON line.company_id = company AND line.id = amount.invoice_line_id
      AND line.document_id = invoice_id
    JOIN trade_order_lines AS ordered ON ordered.company_id = line.company_id AND ordered.id = line.order_line_id
    JOIN vat_rule_versions AS rule ON rule.company_id = line.company_id AND rule.id = amount.rule_id
      AND rule.item_id = ordered.item_id AND rule.version = amount.rule_version
      AND rule.direction = didban_require_invoice_vat.direction
      AND rule.rate_percent = amount.rate_percent AND rule.treatment = amount.treatment
      AND reviewed.document_date BETWEEN rule.effective_from AND rule.effective_through
    JOIN vat_rule_approvals AS approval ON approval.company_id = rule.company_id AND approval.rule_id = rule.id
    WHERE amount.amount_irr * 100 = amount.basis_irr * rule.rate_percent
      AND amount.amount_irr >= 0 AND scale(amount.amount_irr) = 0
      AND EXISTS (
          SELECT 1 FROM jsonb_array_elements(reviewed.operation -> 'lines') AS net
          WHERE net ->> 'invoice_line_id' = line.id::text
            AND (net ->> 'net_irr')::numeric = amount.basis_irr
      );
    IF matched <> source_count OR matched <> jsonb_array_length(vat -> 'lines')
       OR total IS DISTINCT FROM reported_tax OR reviewed.operation ->> 'no_vat_confirmed' <> 'false'
       OR (direction = 'purchase' AND total > 0 AND vat ->> 'recoverable' IS DISTINCT FROM 'true')
    THEN
        RAISE EXCEPTION 'a commercial VAT effect requires approved rules and exact net line evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    IF total > 0 THEN
        SELECT sum(line.amount_irr) INTO ledger_tax
        FROM journal_lines AS line JOIN chart_account_roles AS mapped
          ON mapped.company_id = line.company_id AND mapped.account_id = line.account_id
            AND mapped.role = vat_role
          AND mapped.version = (vat ->> 'account_role_version')::integer
        WHERE line.company_id = company AND line.journal_id = didban_require_invoice_vat.journal_id
          AND line.version = didban_require_invoice_vat.version AND NOT line.is_replacement
          AND line.side = vat_side AND line.account_id::text = vat ->> 'account_id';
        IF total IS DISTINCT FROM ledger_tax THEN
            RAISE EXCEPTION 'the VAT control account must match the approved invoice amount'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN total;
END;
$$;

CREATE OR REPLACE FUNCTION didban_require_purchase_invoice_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    payable_amount numeric;
    vat_amount numeric;
BEGIN
    IF NEW.purchase_invoice_id IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT amount_irr INTO payable_amount FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.purchase_invoice_id AND journal_id = NEW.id;

    vat_amount := didban_require_invoice_vat(
        NEW.company_id, NEW.id, NEW.current_version, NEW.purchase_invoice_id, 'purchase'
    );
    IF payable_amount IS NULL OR payable_amount - vat_amount IS DISTINCT FROM (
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
    vat_amount numeric;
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

    vat_amount := didban_require_invoice_vat(
        NEW.company_id, NEW.id, NEW.current_version, NEW.sales_invoice_id, 'sale'
    );
    IF invoice_timing = 'before_delivery' THEN
        IF receivable_amount - vat_amount IS DISTINCT FROM (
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
    ELSIF receivable_amount - vat_amount IS DISTINCT FROM (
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


ALTER TABLE sales_return_postings ADD COLUMN vat_irr numeric NOT NULL DEFAULT 0
    CHECK (vat_irr >= 0 AND scale(vat_irr) = 0 AND (vat_irr = 0 OR original_amount IS NULL));
ALTER TABLE purchase_return_postings ADD COLUMN vat_irr numeric NOT NULL DEFAULT 0
    CHECK (vat_irr >= 0 AND scale(vat_irr) = 0);
ALTER TABLE purchase_return_postings DROP CONSTRAINT purchase_return_postings_check;
ALTER TABLE purchase_return_postings ADD CONSTRAINT purchase_return_postings_amount_matches CHECK (
    scale(payable_reduction_irr) = 0 AND scale(supplier_claim_irr) = 0
    AND scale(inventory_cost_irr) = 0 AND inventory_cost_irr + vat_irr = payable_reduction_irr + supplier_claim_irr
);

CREATE FUNCTION didban_returned_vat(
    company uuid, source_journal uuid, invoice_line uuid, returned_now numeric, purchase boolean
) RETURNS numeric LANGUAGE plpgsql STABLE AS $$
DECLARE
    full_tax numeric;
    full_quantity numeric;
    earlier numeric;
BEGIN
    SELECT (vat_line ->> 'amount_irr')::numeric, invoice.quantity
    INTO full_tax, full_quantity
    FROM journals AS journal
    JOIN journal_versions AS revision ON revision.company_id = journal.company_id
      AND revision.journal_id = journal.id AND revision.version = journal.current_version
    JOIN trade_document_lines AS invoice ON invoice.company_id = journal.company_id
      AND invoice.document_id = coalesce(journal.purchase_invoice_id, journal.sales_invoice_id)
    CROSS JOIN LATERAL jsonb_array_elements(revision.operation -> 'vat' -> 'lines') AS vat_line
    WHERE journal.company_id = company AND journal.id = source_journal AND journal.posted_at IS NOT NULL
      AND invoice.id = invoice_line AND vat_line ->> 'invoice_line_id' = invoice_line::text;
    IF full_tax IS NULL OR full_tax = 0 THEN
        RETURN 0;
    END IF;
    IF purchase THEN
        SELECT coalesce(sum(quantity), 0) INTO earlier FROM purchase_return_postings
        WHERE company_id = company AND invoice_line_id = invoice_line;
    ELSE
        SELECT coalesce(sum(quantity), 0) INTO earlier FROM sales_return_postings
        WHERE company_id = company AND invoice_line_id = invoice_line;
    END IF;
    IF earlier + returned_now > full_quantity THEN
        RAISE EXCEPTION 'returned VAT exceeds the original invoice quantity'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN div(2 * full_tax * (earlier + returned_now) + full_quantity, 2 * full_quantity)
         - div(2 * full_tax * earlier + full_quantity, 2 * full_quantity);
END;
$$;

CREATE FUNCTION didban_require_return_vat(
    company uuid, source_journal uuid, return_journal uuid, invoice_line uuid,
    returned_now numeric, purchase boolean
) RETURNS numeric LANGUAGE plpgsql AS $$
DECLARE
    tax numeric := didban_returned_vat(company, source_journal, invoice_line, returned_now, purchase);
    vat_account uuid;
    posted_tax numeric;
BEGIN
    IF tax = 0 THEN
        RETURN tax;
    END IF;
    SELECT (revision.operation -> 'vat' ->> 'account_id')::uuid INTO vat_account
    FROM journals AS journal JOIN journal_versions AS revision ON revision.company_id = journal.company_id
      AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE journal.company_id = company AND journal.id = source_journal;
    SELECT sum(line.amount_irr) INTO posted_tax FROM journals AS journal
    JOIN journal_lines AS line ON line.company_id = journal.company_id AND line.journal_id = journal.id
      AND line.version = journal.current_version AND NOT line.is_replacement
    WHERE journal.company_id = company AND journal.id = return_journal AND journal.posted_at IS NOT NULL
      AND line.account_id = vat_account AND line.side = CASE WHEN purchase THEN 'credit' ELSE 'debit' END;
    IF posted_tax IS DISTINCT FROM tax THEN
        RAISE EXCEPTION 'the return journal must reverse the VAT on its original control account'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN tax;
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
    invoice_rate numeric;
    active_rate numeric;
    last_revaluation date;
    revaluation_delta numeric;
    return_date date;
    expected_reduction numeric;
    expected_customer_credit numeric;
    expected_credit_original numeric;
    invoice_journal uuid;
    vat_reversal numeric;
    return_currency text;
    credit_rate numeric;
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
           invoice.carrying_rate_irr, returned.document_date, invoice.currency_code, invoice.journal_id
    INTO original_quantity, original_cost, billed_quantity, billed_value, receivable,
         invoice_rate, return_date, return_currency, invoice_journal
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
    SELECT paid + coalesce(sum(target_amount_irr), 0) INTO paid FROM foreign_return_credit_timeline
    WHERE company_id = NEW.company_id AND target_invoice_id = NEW.invoice_id AND reversal_date IS NULL;
    credit := div(2 * billed_value * (returned_quantity + NEW.quantity) + billed_quantity,
                  2 * billed_quantity)
              - div(2 * billed_value * returned_quantity + billed_quantity, 2 * billed_quantity);
    vat_reversal := didban_require_return_vat(
        NEW.company_id, invoice_journal, NEW.journal_id, NEW.invoice_line_id, NEW.quantity, false
    );
    IF NEW.vat_irr <> vat_reversal THEN
        RAISE EXCEPTION 'a sales return must reverse its original VAT share'
            USING ERRCODE = 'check_violation';
    END IF;
    IF invoice_rate IS NULL THEN
        credit := credit + vat_reversal;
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
        THEN
            RAISE EXCEPTION 'a foreign return requires the matching original invoice amount'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_reduction := least(NEW.original_amount * active_rate, greatest(0,
            receivable + coalesce(revaluation_delta, 0) - paid - already_applied
        ));
        expected_credit_original := coalesce(NEW.credit_original_amount, 0);
        IF (NEW.original_amount - expected_credit_original) * active_rate <> expected_reduction
        THEN
            RAISE EXCEPTION 'a foreign return must first reduce the open receivable'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_customer_credit := 0;
        IF expected_credit_original > 0 THEN
            SELECT rate.rate_irr INTO credit_rate
            FROM currency_rates AS rate JOIN company_currencies AS config
              ON config.company_id = rate.company_id AND config.code = rate.currency_code
              AND config.default_rate_source = rate.source
            WHERE rate.company_id = NEW.company_id AND rate.currency_code = return_currency
              AND rate.effective_date = return_date AND rate.version = NEW.credit_rate_version
              AND NOT rate.is_manual;
            IF credit_rate IS NULL OR NEW.credit_rate_irr IS DISTINCT FROM credit_rate
               OR NEW.credit_currency_code IS DISTINCT FROM return_currency
               OR NEW.credit_rate_date IS DISTINCT FROM return_date THEN
                RAISE EXCEPTION 'foreign return credit requires an evidenced transaction-date rate'
                    USING ERRCODE = 'check_violation';
            END IF;
            expected_customer_credit := expected_credit_original * credit_rate;
        END IF;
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
    vat_reversal := didban_require_return_vat(
        NEW.company_id, invoice_journal, NEW.journal_id, NEW.invoice_line_id, NEW.quantity, true
    );
    IF returned_quantity + NEW.quantity > billed_quantity
        OR NEW.payable_reduction_irr <> least(credit + vat_reversal, greatest(0, payable - paid - already_applied))
        OR NEW.supplier_claim_irr <> credit + vat_reversal - NEW.payable_reduction_irr
        OR NEW.inventory_cost_irr <> credit
        OR NEW.vat_irr <> vat_reversal
    THEN
        RAISE EXCEPTION 'purchase return exceeds or misstates the remaining invoice or its stock cost'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
