ALTER TABLE opening_invoices
    ADD COLUMN currency_code varchar(3),
    ADD COLUMN original_amount numeric,
    ADD COLUMN carrying_rate_irr numeric,
    ADD COLUMN rate_effective_date date,
    ADD COLUMN rate_version integer,
    ADD COLUMN rate_source varchar(120),
    ADD COLUMN rate_confirmation_id uuid,
    ADD FOREIGN KEY (company_id, currency_code, rate_effective_date, rate_version)
        REFERENCES currency_rates (company_id, currency_code, effective_date, version),
    ADD FOREIGN KEY (company_id, rate_confirmation_id)
        REFERENCES currency_rate_confirmations (company_id, id),
    ADD CHECK (num_nonnulls(currency_code, original_amount, carrying_rate_irr,
        rate_effective_date, rate_version, rate_source) IN (0, 6)),
    ADD CHECK (
        (currency_code IS NULL AND rate_confirmation_id IS NULL)
        OR (currency_code <> 'IRR' AND original_amount > 0 AND original_amount < 1e20
            AND scale(original_amount) <= 10 AND carrying_rate_irr > 0
            AND original_amount * carrying_rate_irr = amount_irr
            AND rate_effective_date <= recognized_on
            AND (rate_effective_date < recognized_on) = (rate_confirmation_id IS NOT NULL))
    );

ALTER TABLE fx_invoice_revaluations
    ADD COLUMN opening_invoice_id uuid,
    DROP CONSTRAINT fx_invoice_revaluations_check1,
    DROP CONSTRAINT fx_invoice_revaluations_check2,
    ADD CONSTRAINT fx_invoice_revaluation_single_source
        CHECK (num_nonnulls(sales_invoice_id, purchase_invoice_id, opening_invoice_id) = 1),
    ADD CONSTRAINT fx_invoice_revaluation_matching_id
        CHECK (invoice_id = coalesce(sales_invoice_id, purchase_invoice_id, opening_invoice_id)),
    ADD FOREIGN KEY (company_id, opening_invoice_id)
        REFERENCES opening_invoices (company_id, id);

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

    IF NEW.opening_invoice_id IS NOT NULL THEN
        target := NEW.opening_invoice_id;
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.settlement.invoice:' || NEW.company_id::text || ':' || target::text, 0
        ));
        SELECT invoice.amount_irr, invoice.counterparty_id, invoice.recognized_on
        INTO invoice_amount, invoice_party, invoice_date
        FROM opening_invoices AS invoice
        JOIN settlements AS settlement ON settlement.company_id = invoice.company_id
            AND settlement.id = NEW.settlement_id
        WHERE invoice.company_id = NEW.company_id AND invoice.id = target
            AND invoice.direction = settled_direction
            AND invoice.branch_id IS NOT DISTINCT FROM settlement.branch_id
            AND settlement.currency_code IS NOT DISTINCT FROM invoice.currency_code
            AND settlement.purchase_order_id IS NULL AND settlement.sales_order_id IS NULL
            AND NOT EXISTS (
                SELECT 1 FROM journals AS reversal
                WHERE reversal.company_id = invoice.company_id
                    AND reversal.reverses_id = invoice.source_journal_id
                    AND reversal.posted_at IS NOT NULL
            );
    ELSIF settled_direction = 'receipt' AND NEW.sales_invoice_id IS NOT NULL THEN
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
    SELECT invoice_amount + coalesce(sum(effect.delta_irr), 0) INTO invoice_amount
    FROM fx_invoice_carrying_timeline AS effect
    WHERE effect.company_id = NEW.company_id AND effect.invoice_id = target
      AND effect.reversal_date IS NULL;
    SELECT returned_credit + coalesce(sum(adjustment.amount_irr), 0) INTO returned_credit
    FROM settlement_adjustments AS adjustment
    JOIN journals AS journal ON journal.company_id = adjustment.company_id
      AND journal.id = adjustment.journal_id AND journal.posted_at IS NOT NULL
    JOIN journal_versions AS revision ON revision.company_id = journal.company_id
      AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE adjustment.company_id = NEW.company_id AND adjustment.status = 'posted'
      AND revision.operation->>'target_invoice_id' = target::text
      AND revision.operation->>'direction' = settled_direction
      AND NOT EXISTS (
          SELECT 1 FROM journals AS reversal
          WHERE reversal.company_id = journal.company_id AND reversal.reverses_id = journal.id
            AND reversal.posted_at IS NOT NULL
      );
    IF previously_allocated + returned_credit + NEW.amount_irr > invoice_amount THEN
        RAISE EXCEPTION 'settlement allocations exceed the invoice balance'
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
    carrying_rate := coalesce(latest_rate, carrying_rate);
    invoice_value := invoice_value + coalesce(revaluation_delta, 0);
    direction_sign := CASE source.direction WHEN 'receipt' THEN 1 ELSE -1 END;
    IF NEW.original_amount IS NULL OR NEW.original_amount <= 0
        OR invoice_original IS NULL OR carrying_rate IS NULL
        OR NEW.carrying_rate_irr IS DISTINCT FROM carrying_rate
        OR NEW.settlement_rate_irr IS DISTINCT FROM source.settlement_rate_irr
        OR invoice_value - allocated_irr <> (invoice_original - allocated_original) * carrying_rate
        OR NEW.original_amount + allocated_original > invoice_original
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
