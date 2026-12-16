ALTER TABLE sales_return_postings
    ADD COLUMN credit_original_amount numeric,
    ADD COLUMN credit_currency_code varchar(3),
    ADD COLUMN credit_rate_irr numeric,
    ADD COLUMN credit_rate_date date,
    ADD COLUMN credit_rate_version integer,
    DROP CONSTRAINT sales_return_original_currency,
    ADD CONSTRAINT sales_return_original_currency CHECK (
        num_nonnulls(original_amount, original_sale_value_irr) = 0
        OR (num_nonnulls(original_amount, original_sale_value_irr) = 2
            AND original_amount > 0 AND original_amount < 1e20 AND scale(original_amount) <= 10
            AND original_sale_value_irr > 0 AND scale(original_sale_value_irr) = 0)
    ),
    ADD CONSTRAINT sales_return_foreign_credit CHECK (
        (num_nonnulls(credit_original_amount, credit_currency_code, credit_rate_irr,
                      credit_rate_date, credit_rate_version) = 0
            AND (original_amount IS NULL OR customer_credit_irr = 0))
        OR (num_nonnulls(credit_original_amount, credit_currency_code, credit_rate_irr,
                         credit_rate_date, credit_rate_version) = 5
            AND original_amount IS NOT NULL AND credit_original_amount > 0
            AND credit_original_amount <= original_amount AND scale(credit_original_amount) <= 10
            AND credit_currency_code <> 'IRR' AND credit_rate_irr > 0
            AND credit_original_amount * credit_rate_irr = customer_credit_irr)
    ),
    ADD FOREIGN KEY (company_id, credit_currency_code, credit_rate_date, credit_rate_version)
        REFERENCES currency_rates (company_id, currency_code, effective_date, version);

ALTER TABLE fx_invoice_revaluations
    ADD COLUMN customer_return_id uuid,
    DROP CONSTRAINT fx_invoice_revaluation_single_source,
    DROP CONSTRAINT fx_invoice_revaluation_matching_id,
    ADD CONSTRAINT fx_invoice_revaluation_single_source CHECK (
        num_nonnulls(sales_invoice_id, purchase_invoice_id, opening_invoice_id, customer_return_id) = 1
    ),
    ADD CONSTRAINT fx_invoice_revaluation_matching_id CHECK (
        invoice_id = coalesce(sales_invoice_id, purchase_invoice_id, opening_invoice_id, customer_return_id)
    ),
    ADD FOREIGN KEY (company_id, customer_return_id)
        REFERENCES sales_return_postings (company_id, return_id);

ALTER TABLE settlement_adjustments
    ADD COLUMN original_amount numeric CHECK (
        original_amount > 0 AND original_amount < 1e20 AND scale(original_amount) <= 10
        AND direction IN ('refund', 'offset')
    );

CREATE VIEW foreign_return_credit_timeline WITH (security_invoker = true) AS
SELECT action.company_id, (revision.operation ->> 'source_return_id')::uuid AS return_id,
       journal.id AS journal_id, revision.document_date,
       reversed_version.document_date AS reversal_date, action.original_amount,
       (revision.operation -> 'foreign_credit' ->> 'carrying_reduction_irr')::numeric
           AS carrying_reduction_irr,
       (revision.operation ->> 'target_invoice_id')::uuid AS target_invoice_id,
       action.amount_irr AS target_amount_irr
FROM settlement_adjustments AS action
JOIN journals AS journal ON journal.company_id = action.company_id
  AND journal.id = action.journal_id AND journal.posted_at IS NOT NULL
JOIN journal_versions AS revision ON revision.company_id = journal.company_id
  AND revision.journal_id = journal.id AND revision.version = journal.current_version
LEFT JOIN journals AS reversal ON reversal.company_id = journal.company_id
  AND reversal.reverses_id = journal.id AND reversal.posted_at IS NOT NULL
LEFT JOIN journal_versions AS reversed_version ON reversed_version.company_id = reversal.company_id
  AND reversed_version.journal_id = reversal.id AND reversed_version.version = reversal.current_version
WHERE action.status = 'posted' AND action.original_amount IS NOT NULL
  AND revision.operation ->> 'workflow' = 'settlement_adjustment';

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
    ) OR EXISTS (
        SELECT 1 FROM foreign_return_credit_timeline
        WHERE company_id = company AND target_invoice_id = invoice
          AND (document_date > event_date OR reversal_date > event_date)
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
    expected_credit_original numeric;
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
           invoice.carrying_rate_irr, returned.document_date, invoice.currency_code
    INTO original_quantity, original_cost, billed_quantity, billed_value, receivable,
         invoice_rate, return_date, return_currency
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
    SELECT coalesce(sum(posting.original_amount - coalesce(posting.credit_original_amount, 0)), 0), coalesce(sum(posting.receivable_reduction_irr), 0)
    INTO returned_original, returned_irr
    FROM sales_return_postings AS posting
    WHERE posting.company_id = NEW.company_id AND posting.invoice_id = NEW.sales_invoice_id;
    SELECT returned_original + coalesce(sum(original_amount), 0),
           returned_irr + coalesce(sum(target_amount_irr), 0)
    INTO returned_original, returned_irr
    FROM foreign_return_credit_timeline
    WHERE company_id = NEW.company_id AND target_invoice_id = target AND reversal_date IS NULL;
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

CREATE FUNCTION didban_guard_foreign_credit_adjustment() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    reviewed journal_versions%ROWTYPE;
    credit sales_return_postings%ROWTYPE;
    source_return uuid;
    spent_original numeric;
    carried numeric;
    revaluation_date date;
    paying_rate numeric;
    target uuid;
    target_amount numeric;
    target_rate numeric;
    target_original numeric;
    target_spent numeric;
BEGIN
    SELECT revision.* INTO reviewed
    FROM journals AS journal JOIN journal_versions AS revision ON revision.company_id = journal.company_id
      AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
      AND journal.posted_at IS NOT NULL AND revision.branch_id IS NOT DISTINCT FROM NEW.branch_id
      AND revision.operation ->> 'workflow' = 'settlement_adjustment'
      AND revision.operation ->> 'action_id' = NEW.id::text
      AND revision.operation ->> 'kind' = NEW.direction;
    source_return := (reviewed.operation ->> 'source_return_id')::uuid;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || source_return::text, 0
    ));
    SELECT posting.* INTO credit FROM sales_return_postings AS posting
    JOIN trade_returns AS returned ON returned.company_id = posting.company_id AND returned.id = posting.return_id
    WHERE posting.company_id = NEW.company_id AND posting.return_id = source_return
      AND posting.invoice_id = NEW.source_invoice_id AND returned.status = 'posted'
      AND returned.counterparty_id = NEW.counterparty_id AND returned.document_date <= reviewed.document_date
      AND returned.branch_id IS NOT DISTINCT FROM NEW.branch_id;
    SELECT rate_irr, revalued_on INTO carried, revaluation_date
    FROM fx_invoice_carrying_timeline
    WHERE company_id = NEW.company_id AND invoice_id = source_return AND reversal_date IS NULL
    ORDER BY revalued_on DESC, journal_id DESC LIMIT 1;
    SELECT coalesce(sum(original_amount), 0) INTO spent_original FROM foreign_return_credit_timeline
    WHERE company_id = NEW.company_id AND return_id = source_return AND reversal_date IS NULL;
    IF credit.credit_original_amount IS NULL OR revaluation_date >= reviewed.document_date
       OR spent_original + NEW.original_amount > credit.credit_original_amount
       OR reviewed.operation -> 'foreign_credit' ->> 'currency_code' IS DISTINCT FROM credit.credit_currency_code
       OR (reviewed.operation -> 'foreign_credit' ->> 'original_amount')::numeric IS DISTINCT FROM NEW.original_amount
       OR (reviewed.operation -> 'foreign_credit' ->> 'carrying_reduction_irr')::numeric IS DISTINCT FROM
           NEW.original_amount * coalesce(carried, credit.credit_rate_irr)
       OR EXISTS (
           SELECT 1 FROM foreign_return_credit_timeline WHERE company_id = NEW.company_id
             AND return_id = source_return
             AND (document_date > reviewed.document_date OR reversal_date > reviewed.document_date)
       ) THEN
        RAISE EXCEPTION 'a foreign customer credit adjustment requires the current original and carrying amounts'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.direction = 'refund' THEN
        SELECT rate.rate_irr INTO paying_rate FROM currency_rates AS rate
        WHERE rate.company_id = NEW.company_id AND rate.currency_code = credit.credit_currency_code
          AND rate.effective_date = reviewed.document_date
          AND rate.version::text = reviewed.operation -> 'foreign_credit' ->> 'refund_rate_version'
          AND rate.source = reviewed.operation -> 'foreign_credit' ->> 'refund_rate_source'
          AND NOT rate.is_manual;
        IF NEW.amount_irr IS DISTINCT FROM NEW.original_amount * paying_rate THEN
            RAISE EXCEPTION 'the foreign refund amount must match its documented rate'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSE
        target := (reviewed.operation ->> 'target_invoice_id')::uuid;
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.settlement.invoice:' || NEW.company_id::text || ':' || target::text, 0
        ));
        SELECT obligation.original_amount, obligation.initial_rate
        INTO target_original, target_rate
        FROM (
            SELECT invoice.original_amount, invoice.carrying_rate_irr AS initial_rate,
                   invoice.customer_id AS party, doc.branch_id, doc.document_date AS opened_on
            FROM sales_invoice_receivables AS invoice
            JOIN trade_documents AS doc ON doc.company_id = invoice.company_id AND doc.id = invoice.invoice_id
            WHERE invoice.company_id = NEW.company_id AND invoice.invoice_id = target
              AND invoice.currency_code = credit.credit_currency_code
            UNION ALL
            SELECT invoice.original_amount, invoice.carrying_rate_irr, invoice.counterparty_id,
                   invoice.branch_id, invoice.recognized_on
            FROM opening_invoices AS invoice
            WHERE invoice.company_id = NEW.company_id AND invoice.id = target
              AND invoice.currency_code = credit.credit_currency_code AND invoice.direction = 'receipt'
              AND NOT EXISTS (
                  SELECT 1 FROM journals AS reversal WHERE reversal.company_id = invoice.company_id
                    AND reversal.reverses_id = invoice.source_journal_id AND reversal.posted_at IS NOT NULL
              )
        ) AS obligation
        WHERE obligation.party = NEW.counterparty_id AND obligation.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND obligation.opened_on <= reviewed.document_date;
        SELECT rate_irr, revalued_on INTO paying_rate, revaluation_date
        FROM fx_invoice_carrying_timeline
        WHERE company_id = NEW.company_id AND invoice_id = target AND reversal_date IS NULL
        ORDER BY revalued_on DESC, journal_id DESC LIMIT 1;
        SELECT coalesce(sum(effect.original), 0) INTO target_spent
        FROM (
            SELECT original_amount AS original FROM settlement_allocation_timeline
            WHERE company_id = NEW.company_id AND sales_invoice_id = target AND reversal_date IS NULL
            UNION ALL
            SELECT original_amount - coalesce(credit_original_amount, 0) FROM sales_return_postings
            WHERE company_id = NEW.company_id AND invoice_id = target
            UNION ALL
            SELECT original_amount FROM foreign_return_credit_timeline
            WHERE company_id = NEW.company_id AND target_invoice_id = target AND reversal_date IS NULL
        ) AS effect;
        target_amount := NEW.original_amount * coalesce(paying_rate, target_rate);
        IF target = NEW.source_invoice_id OR target_original IS NULL
           OR target_spent + NEW.original_amount > target_original
           OR revaluation_date >= reviewed.document_date
           OR didban_has_later_settlement_effect(NEW.company_id, target, reviewed.document_date)
           OR NEW.amount_irr IS DISTINCT FROM target_amount THEN
            RAISE EXCEPTION 'a foreign customer credit offset requires eligible original receivable capacity'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER settlement_adjustments_guard_foreign_credit
    BEFORE INSERT OR UPDATE ON settlement_adjustments FOR EACH ROW
    WHEN (NEW.status = 'posted' AND NEW.original_amount IS NOT NULL)
    EXECUTE FUNCTION didban_guard_foreign_credit_adjustment();
