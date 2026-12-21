ALTER TABLE purchase_return_postings ADD COLUMN original_amount numeric;
ALTER TABLE purchase_return_postings ADD COLUMN credit_original_amount numeric;
ALTER TABLE purchase_return_postings ADD COLUMN credit_currency_code varchar(3);
ALTER TABLE purchase_return_postings ADD COLUMN credit_rate_irr numeric;
ALTER TABLE purchase_return_postings ADD COLUMN credit_rate_date date;
ALTER TABLE purchase_return_postings ADD COLUMN credit_rate_version integer;
ALTER TABLE purchase_return_postings ADD COLUMN exchange_difference_irr numeric NOT NULL DEFAULT 0;
ALTER TABLE purchase_return_postings ADD FOREIGN KEY (company_id, credit_currency_code, credit_rate_date, credit_rate_version)
    REFERENCES currency_rates (company_id, currency_code, effective_date, version);
ALTER TABLE purchase_return_postings ADD CHECK (
    (original_amount IS NULL AND exchange_difference_irr = 0 AND num_nonnulls(credit_original_amount, credit_currency_code, credit_rate_irr, credit_rate_date, credit_rate_version) = 0)
    OR (original_amount > 0 AND original_amount < 1e20 AND scale(original_amount) <= 10 AND receipt_line_id IS NULL
        AND scale(exchange_difference_irr) = 0
        AND ((supplier_claim_irr = 0 AND num_nonnulls(credit_original_amount, credit_currency_code, credit_rate_irr, credit_rate_date, credit_rate_version) = 0)
          OR (num_nonnulls(credit_original_amount, credit_currency_code, credit_rate_irr, credit_rate_date, credit_rate_version) = 5
            AND credit_original_amount > 0 AND credit_original_amount <= original_amount AND scale(credit_original_amount) <= 10
            AND credit_rate_irr > 0 AND credit_currency_code <> 'IRR' AND credit_original_amount * credit_rate_irr = supplier_claim_irr)))
);
ALTER TABLE purchase_return_postings DROP CONSTRAINT purchase_return_postings_amount_matches;
ALTER TABLE purchase_return_postings ADD CONSTRAINT purchase_return_postings_amount_matches CHECK (
    scale(payable_reduction_irr) = 0 AND scale(supplier_claim_irr) = 0 AND scale(inventory_cost_irr) = 0
    AND inventory_cost_irr + service_cost_irr - vat_cost_reallocation_irr - landed_expense_irr - landed_claim_irr
        - linked_freight_expense_irr - linked_freight_claim_irr - price_difference_irr + vat_irr + exchange_difference_irr
        = payable_reduction_irr + supplier_claim_irr
);
ALTER TABLE fx_invoice_revaluations ADD COLUMN supplier_return_id uuid;
ALTER TABLE fx_invoice_revaluations DROP CONSTRAINT fx_invoice_revaluation_single_source;
ALTER TABLE fx_invoice_revaluations DROP CONSTRAINT fx_invoice_revaluation_matching_id;
ALTER TABLE fx_invoice_revaluations ADD CONSTRAINT fx_invoice_revaluation_single_source CHECK (
    num_nonnulls(sales_invoice_id,purchase_invoice_id,opening_invoice_id,customer_return_id,supplier_return_id) = 1);
ALTER TABLE fx_invoice_revaluations ADD CONSTRAINT fx_invoice_revaluation_matching_id CHECK (
    invoice_id = coalesce(sales_invoice_id,purchase_invoice_id,opening_invoice_id,customer_return_id,supplier_return_id));
ALTER TABLE fx_invoice_revaluations ADD FOREIGN KEY (company_id,supplier_return_id)
    REFERENCES purchase_return_postings (company_id,return_id);

CREATE OR REPLACE FUNCTION didban_verify_service_return(posting purchase_return_postings) RETURNS void LANGUAGE plpgsql AS $$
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
    currency varchar(3);
    invoice_original numeric;
    initial_rate numeric;
    unit_currency numeric;
    used_original numeric;
    prior_rate numeric;
    prior_day date;
    expected_original numeric;
    expected_applied numeric;
    expected_excess numeric;
    quoted currency_rates%ROWTYPE;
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
    SELECT bill.currency_code, bill.original_amount, bill.carrying_rate_irr, source.unit_price_currency
    INTO currency, invoice_original, initial_rate, unit_currency
    FROM purchase_invoice_payables bill JOIN trade_document_lines source
        ON source.company_id = bill.company_id AND source.document_id = bill.invoice_id
    WHERE bill.company_id = posting.company_id AND bill.invoice_id = posting.invoice_id
        AND source.id = posting.invoice_line_id;
    IF currency IS NOT NULL THEN
        SELECT rate_irr, revalued_on INTO prior_rate, prior_day FROM fx_invoice_carrying_timeline
        WHERE company_id = posting.company_id AND invoice_id = posting.invoice_id AND reversal_date IS NULL
        ORDER BY revalued_on DESC, journal_id DESC LIMIT 1;
        IF prior_day >= return_day THEN RAISE EXCEPTION 'a foreign return must follow its latest revaluation' USING ERRCODE = '23514'; END IF;
        SELECT coalesce(sum(original),0) INTO used_original FROM (
            SELECT original_amount AS original FROM settlement_allocation_timeline
            WHERE company_id = posting.company_id AND purchase_invoice_id = posting.invoice_id AND reversal_date IS NULL
            UNION ALL SELECT original_amount - coalesce(credit_original_amount,0) FROM purchase_return_postings
            WHERE company_id = posting.company_id AND invoice_id = posting.invoice_id
            UNION ALL SELECT original_amount FROM foreign_return_credit_timeline
            WHERE company_id = posting.company_id AND target_invoice_id = posting.invoice_id AND reversal_date IS NULL
        ) used;
        expected_original := unit_currency * posting.quantity + coalesce((
            SELECT (entry ->> 'amount_original')::numeric * posting.quantity / full_quantity
            FROM jsonb_array_elements(original_op #> '{vat,lines}') entry
            WHERE entry ->> 'invoice_line_id' = posting.invoice_line_id::text
        ), 0);
        expected_applied := least(expected_original, greatest(0, invoice_original-used_original));
        expected_excess := expected_original - expected_applied;
        IF posting.original_amount IS DISTINCT FROM expected_original OR expected_original * initial_rate <> net + tax
            OR posting.payable_reduction_irr <> expected_applied * coalesce(prior_rate, initial_rate)
            OR coalesce(posting.credit_original_amount,0) <> expected_excess
        THEN RAISE EXCEPTION 'foreign service return must preserve original currency and carried payable' USING ERRCODE = '23514'; END IF;
        IF expected_excess > 0 THEN
            SELECT * INTO quoted FROM currency_rates WHERE company_id = posting.company_id
                AND currency_code = currency AND effective_date = posting.credit_rate_date AND version = posting.credit_rate_version;
            IF quoted.currency_code IS NULL OR posting.credit_currency_code <> currency
                OR quoted.rate_irr <> posting.credit_rate_irr OR quoted.effective_date > return_day
                OR (quoted.effective_date <> return_day OR quoted.is_manual) AND NOT EXISTS (
                    SELECT 1 FROM currency_rate_confirmations confirmation WHERE confirmation.company_id = quoted.company_id
                        AND confirmation.currency_code = currency AND confirmation.target_date = return_day
                        AND confirmation.rate_effective_date = quoted.effective_date AND confirmation.rate_version = quoted.version
                        AND confirmation.rate_irr = quoted.rate_irr AND confirmation.source = quoted.source)
            THEN RAISE EXCEPTION 'foreign supplier claim requires the confirmed original rate' USING ERRCODE = '23514'; END IF;
        END IF;
        IF posting.exchange_difference_irr <> posting.payable_reduction_irr + posting.supplier_claim_irr - net - tax THEN
            RAISE EXCEPTION 'foreign return exchange difference must be exact' USING ERRCODE = '23514'; END IF;
        SELECT coalesce(sum(CASE WHEN line.side='credit' THEN amount_irr ELSE -amount_irr END),0) INTO actual
            FROM journal_lines line JOIN journals entry ON entry.company_id=line.company_id AND entry.id=line.journal_id AND entry.current_version=line.version
            WHERE line.company_id=posting.company_id AND line.journal_id=posting.journal_id AND line.account_id::text=return_op->>'exchange_account_id';
        IF actual <> posting.exchange_difference_irr THEN RAISE EXCEPTION 'foreign return must post its exchange difference' USING ERRCODE = '23514'; END IF;
    ELSIF posting.original_amount IS NOT NULL THEN RAISE EXCEPTION 'rial return cannot carry foreign evidence' USING ERRCODE = '23514'; END IF;
    IF earlier + posting.quantity > full_quantity OR net <= 0
        OR posting.service_cost_irr <> net + (CASE WHEN capitalized THEN tax ELSE 0 END)
        OR posting.vat_irr <> (CASE WHEN capitalized THEN 0 ELSE tax END)
        OR (currency IS NULL AND (posting.payable_reduction_irr <> least(credit, greatest(0, payable-paid-previous_credit))
        OR posting.supplier_claim_irr <> credit - posting.payable_reduction_irr))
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
    SELECT returned_original + coalesce(sum(posting.original_amount - coalesce(posting.credit_original_amount, 0)), 0),
           returned_irr + coalesce(sum(posting.payable_reduction_irr), 0)
    INTO returned_original, returned_irr FROM purchase_return_postings posting
    WHERE posting.company_id = NEW.company_id AND posting.invoice_id = NEW.purchase_invoice_id;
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


CREATE OR REPLACE FUNCTION didban_has_later_settlement_effect(company uuid, invoice uuid, event_date date)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM settlement_allocation_timeline
        WHERE company_id = company
          AND (sales_invoice_id = invoice OR purchase_invoice_id = invoice)
          AND (settlement_date > event_date OR reversal_date > event_date)
    ) OR EXISTS (
        SELECT 1 FROM (SELECT company_id, invoice_id, return_id, original_amount FROM sales_return_postings UNION ALL SELECT company_id, invoice_id, return_id, original_amount FROM purchase_return_postings) AS posting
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


CREATE OR REPLACE FUNCTION didban_guard_foreign_credit_adjustment() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    reviewed journal_versions%ROWTYPE;
    credit record;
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
    SELECT posting.* INTO credit FROM (
        SELECT company_id, return_id, invoice_id, credit_original_amount, credit_currency_code, credit_rate_irr, 'receipt' AS direction FROM sales_return_postings
        UNION ALL
        SELECT company_id, return_id, invoice_id, credit_original_amount, credit_currency_code, credit_rate_irr, 'payment' AS direction FROM purchase_return_postings
    ) AS posting
    JOIN trade_returns AS returned ON returned.company_id = posting.company_id AND returned.id = posting.return_id
    WHERE posting.company_id = NEW.company_id AND posting.return_id = source_return
      AND posting.invoice_id = NEW.source_invoice_id AND returned.status = 'posted'
      AND returned.counterparty_id = NEW.counterparty_id AND returned.document_date <= reviewed.document_date
      AND returned.branch_id IS NOT DISTINCT FROM NEW.branch_id
      AND posting.direction = reviewed.operation ->> 'direction';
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
        RAISE EXCEPTION 'a foreign return credit adjustment requires the current original and carrying amounts'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.direction = 'refund' THEN
        SELECT rate.rate_irr INTO paying_rate FROM currency_rates AS rate
        WHERE rate.company_id = NEW.company_id AND rate.currency_code = credit.credit_currency_code
          AND rate.effective_date = coalesce((reviewed.operation #>> '{foreign_credit,refund_rate_date}')::date, reviewed.document_date)
          AND rate.effective_date <= reviewed.document_date
          AND rate.version::text = reviewed.operation -> 'foreign_credit' ->> 'refund_rate_version'
          AND rate.source = reviewed.operation -> 'foreign_credit' ->> 'refund_rate_source'
          AND ((rate.effective_date = reviewed.document_date AND NOT rate.is_manual)
            OR EXISTS (SELECT 1 FROM currency_rate_confirmations confirmation
                WHERE confirmation.company_id = rate.company_id AND confirmation.currency_code = rate.currency_code
                    AND confirmation.target_date = reviewed.document_date AND confirmation.rate_effective_date = rate.effective_date
                    AND confirmation.rate_version = rate.version AND confirmation.rate_irr = rate.rate_irr
                    AND confirmation.source = rate.source));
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
              AND invoice.currency_code = credit.credit_currency_code AND credit.direction = 'receipt'
            UNION ALL
            SELECT invoice.original_amount, invoice.carrying_rate_irr, invoice.supplier_id, doc.branch_id, doc.document_date
            FROM purchase_invoice_payables AS invoice
            JOIN trade_documents AS doc ON doc.company_id = invoice.company_id AND doc.id = invoice.invoice_id
            WHERE invoice.company_id = NEW.company_id AND invoice.invoice_id = target
              AND invoice.currency_code = credit.credit_currency_code AND credit.direction = 'payment'
            UNION ALL
            SELECT invoice.original_amount, invoice.carrying_rate_irr, invoice.counterparty_id,
                   invoice.branch_id, invoice.recognized_on
            FROM opening_invoices AS invoice
            WHERE invoice.company_id = NEW.company_id AND invoice.id = target
              AND invoice.currency_code = credit.credit_currency_code AND invoice.direction = credit.direction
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
            WHERE company_id = NEW.company_id AND coalesce(sales_invoice_id, purchase_invoice_id) = target AND reversal_date IS NULL
            UNION ALL
            SELECT original_amount - coalesce(credit_original_amount, 0) FROM sales_return_postings
            WHERE company_id = NEW.company_id AND invoice_id = target
            UNION ALL
            SELECT original_amount - coalesce(credit_original_amount, 0) FROM purchase_return_postings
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
            RAISE EXCEPTION 'a foreign return credit offset requires eligible original invoice capacity'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;



CREATE FUNCTION didban_guard_foreign_service_payable() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    source trade_documents%ROWTYPE;
    approved jsonb;
    total_original_tax numeric;
BEGIN
    SELECT * INTO source FROM trade_documents WHERE company_id = NEW.company_id AND id = NEW.invoice_id;
    IF source.warehouse_id IS NOT NULL OR source.currency_code IS NULL THEN RETURN NEW; END IF;
    SELECT revision.operation INTO approved FROM journals entry JOIN journal_versions revision
        ON revision.company_id = entry.company_id AND revision.journal_id = entry.id AND revision.version = entry.current_version
        WHERE entry.company_id = NEW.company_id AND entry.id = NEW.journal_id AND entry.posted_at IS NOT NULL;
    IF approved IS NULL OR NEW.currency_code IS DISTINCT FROM source.currency_code
        OR NEW.carrying_rate_irr IS DISTINCT FROM source.rate_irr
        OR NEW.rate_effective_date IS DISTINCT FROM source.rate_effective_date
        OR NEW.rate_version IS DISTINCT FROM source.rate_version
        OR NEW.rate_source IS DISTINCT FROM source.rate_source THEN
        RAISE EXCEPTION 'foreign service payable requires approved invoice currency and rate' USING ERRCODE = '23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM jsonb_array_elements(approved #> '{vat,lines}') entry
        JOIN trade_document_lines AS line ON line.company_id = NEW.company_id
            AND line.id::text = entry ->> 'invoice_line_id' AND line.document_id = NEW.invoice_id
        WHERE (entry ->> 'basis_original')::numeric IS DISTINCT FROM line.quantity * line.unit_price_currency
            OR (entry ->> 'amount_original')::numeric * 100 IS DISTINCT FROM
                line.quantity * line.unit_price_currency * (entry ->> 'rate_percent')::numeric
            OR (entry ->> 'amount_original')::numeric * source.rate_irr IS DISTINCT FROM (entry ->> 'amount_irr')::numeric
    ) THEN RAISE EXCEPTION 'foreign service VAT must preserve original currency basis' USING ERRCODE = '23514'; END IF;
    SELECT coalesce(sum((entry ->> 'amount_original')::numeric), 0) INTO total_original_tax
        FROM jsonb_array_elements(approved #> '{vat,lines}') entry;
    IF total_original_tax IS DISTINCT FROM coalesce((approved #>> '{vat,total_original}')::numeric, 0)
        OR NEW.original_amount IS DISTINCT FROM source.original_currency_amount + total_original_tax
        OR NEW.original_amount IS DISTINCT FROM (approved ->> 'payable_original_amount')::numeric
        OR NEW.amount_irr IS DISTINCT FROM NEW.original_amount * source.rate_irr
    THEN RAISE EXCEPTION 'foreign service payable must include exact original VAT' USING ERRCODE = '23514'; END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER foreign_service_payable_currency_guard
    BEFORE INSERT ON purchase_invoice_payables FOR EACH ROW EXECUTE FUNCTION didban_guard_foreign_service_payable();
