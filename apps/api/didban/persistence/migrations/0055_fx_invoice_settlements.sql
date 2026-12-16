-- D20: allocate foreign receipts and payments at the invoice's carrying rate.
ALTER TABLE settlements ADD CONSTRAINT settlements_fx_exact_evidence CHECK (
    currency_code IS NULL OR (
        currency_code <> 'IRR' AND instrument_kind IN ('cash_box', 'bank_account')
        AND original_amount IS NOT NULL AND original_amount > 0
        AND settlement_rate_irr IS NOT NULL AND settlement_rate_irr > 0
        AND settlement_rate_effective_date IS NOT NULL
        AND settlement_rate_effective_date <= settlement_date
        AND settlement_rate_version IS NOT NULL AND settlement_rate_version >= 1
        AND settlement_rate_source IS NOT NULL
        AND amount_irr = original_amount * settlement_rate_irr
    )
) NOT VALID;

ALTER TABLE settlements ADD CONSTRAINT settlements_fx_rate_version
    FOREIGN KEY (company_id, currency_code, settlement_rate_effective_date, settlement_rate_version)
    REFERENCES currency_rates (company_id, currency_code, effective_date, version) NOT VALID;

CREATE OR REPLACE VIEW settlement_allocation_timeline WITH (security_invoker = true) AS
SELECT allocation.company_id, allocation.settlement_id, allocation.sales_invoice_id,
       allocation.purchase_invoice_id, allocation.amount_irr, settled.settlement_date,
       revision.document_date AS reversal_date, allocation.original_amount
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
  AND revision.version = reversal.current_version
UNION ALL
SELECT company_id, settlement_id, sales_invoice_id, purchase_invoice_id, amount_irr,
       document_date, NULL::date, NULL::numeric
FROM posted_advance_applications;

CREATE FUNCTION didban_guard_fx_settlement_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source settlements%ROWTYPE;
    invoice_currency text;
    invoice_original numeric;
    invoice_value numeric;
    carrying_rate numeric;
    allocated_original numeric;
    allocated_irr numeric;
    target uuid := coalesce(NEW.sales_invoice_id, NEW.purchase_invoice_id);
    direction_sign integer;
BEGIN
    SELECT * INTO STRICT source FROM settlements
    WHERE company_id = NEW.company_id AND id = NEW.settlement_id;
    IF NEW.sales_invoice_id IS NOT NULL THEN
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

    direction_sign := CASE source.direction WHEN 'receipt' THEN 1 ELSE -1 END;
    IF NEW.original_amount IS NULL OR NEW.original_amount <= 0
        OR invoice_original IS NULL OR carrying_rate IS NULL
        OR NEW.carrying_rate_irr IS DISTINCT FROM carrying_rate
        OR NEW.settlement_rate_irr IS DISTINCT FROM source.settlement_rate_irr
        OR invoice_value <> invoice_original * carrying_rate
        OR allocated_irr <> allocated_original * carrying_rate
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

CREATE TRIGGER settlement_allocations_verify_fx
    BEFORE INSERT ON settlement_allocations
    FOR EACH ROW EXECUTE FUNCTION didban_guard_fx_settlement_allocation();

CREATE OR REPLACE FUNCTION didban_guard_settlement_posting() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM settlements AS settlement
        JOIN journals AS journal
          ON journal.company_id = settlement.company_id AND journal.settlement_id = settlement.id
        JOIN journal_versions AS revision
          ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
          AND revision.version = journal.current_version
        WHERE settlement.company_id = NEW.company_id AND settlement.id = NEW.settlement_id
          AND journal.id = NEW.journal_id AND journal.posted_at IS NOT NULL
          AND revision.document_date = settlement.settlement_date
          AND revision.branch_id IS NOT DISTINCT FROM settlement.branch_id
          AND (
            (settlement.currency_code IS NULL
                AND NEW.allocated_irr + NEW.advance_irr = settlement.amount_irr)
            OR (settlement.currency_code IS NOT NULL AND NEW.advance_irr = 0 AND EXISTS (
                SELECT 1 FROM currency_rates AS rate
                JOIN master_data_records AS instrument
                  ON instrument.company_id = settlement.company_id
                  AND instrument.id = settlement.instrument_id
                  AND instrument.kind = settlement.instrument_kind
                  AND instrument.currency_code = settlement.currency_code
                WHERE rate.company_id = settlement.company_id
                  AND rate.currency_code = settlement.currency_code
                  AND rate.effective_date = settlement.settlement_rate_effective_date
                  AND rate.version = settlement.settlement_rate_version
                  AND rate.rate_irr = settlement.settlement_rate_irr
                  AND rate.source = settlement.settlement_rate_source
                  AND (NOT rate.is_manual OR rate.reason IS NOT NULL)
                  AND (rate.effective_date = settlement.settlement_date OR EXISTS (
                      SELECT 1 FROM currency_rate_confirmations AS confirmation
                      WHERE confirmation.company_id = rate.company_id
                        AND confirmation.currency_code = rate.currency_code
                        AND confirmation.target_date = settlement.settlement_date
                        AND confirmation.rate_effective_date = rate.effective_date
                        AND confirmation.rate_version = rate.version
                        AND confirmation.rate_irr = rate.rate_irr
                        AND confirmation.source = rate.source
                        AND confirmation.id::text = revision.operation #>> '{source,rate_confirmation_id}'
                  ))
            ))
          )
    ) THEN
        RAISE EXCEPTION 'a settlement posting requires its posted journal and an exact split'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION didban_require_settlement_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source settlements%ROWTYPE;
    allocated numeric;
    allocation_total numeric;
    original_total numeric;
    gains numeric;
    losses numeric;
    expected_total numeric;
    debit_amount numeric;
    credit_amount numeric;
BEGIN
    SELECT * INTO STRICT source FROM settlements
    WHERE company_id = NEW.company_id AND id = NEW.settlement_id;
    SELECT allocated_irr INTO allocated FROM settlement_postings
    WHERE company_id = NEW.company_id AND settlement_id = NEW.settlement_id AND journal_id = NEW.id;

    SELECT coalesce(sum(amount_irr), 0), coalesce(sum(original_amount), 0),
           coalesce(sum(exchange_difference_irr) FILTER (WHERE exchange_difference_irr > 0), 0),
          -coalesce(sum(exchange_difference_irr) FILTER (WHERE exchange_difference_irr < 0), 0)
    INTO allocation_total, original_total, gains, losses
    FROM settlement_allocations WHERE company_id = NEW.company_id AND settlement_id = NEW.settlement_id;

    expected_total := source.amount_irr;
    IF source.currency_code IS NOT NULL THEN
        IF original_total IS DISTINCT FROM source.original_amount
            OR gains - losses <> (CASE source.direction
                WHEN 'receipt' THEN source.amount_irr - allocated
                ELSE allocated - source.amount_irr END)
        THEN
            RAISE EXCEPTION 'a foreign settlement must allocate its exact original amount and exchange difference'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_total := expected_total + CASE source.direction
            WHEN 'receipt' THEN losses ELSE gains END;
    END IF;

    SELECT sum(amount_irr) FILTER (WHERE side = 'debit'), sum(amount_irr) FILTER (WHERE side = 'credit')
    INTO debit_amount, credit_amount
    FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
        AND version = NEW.current_version AND NOT is_replacement;

    IF allocated IS DISTINCT FROM allocation_total
        OR debit_amount IS DISTINCT FROM expected_total OR credit_amount IS DISTINCT FROM expected_total
    THEN
        RAISE EXCEPTION 'a posted settlement journal requires its exact settlement effects'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

-- Foreign reversals use the original entries and restore dated allocation capacity.
CREATE OR REPLACE FUNCTION didban_guard_settlement_reversal() RETURNS trigger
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
    IF (
        coalesce(original.currency_code, 'IRR') = 'IRR'
        AND original.instrument_kind NOT IN ('cash_box', 'check')
    ) OR (
        coalesce(original.currency_code, 'IRR') <> 'IRR'
        AND original.instrument_kind NOT IN ('cash_box', 'bank_account')
    )
        OR NEW.request_key NOT LIKE 'system:settlement:reverse:' || NEW.reverses_id::text || ':%'
    THEN
        RAISE EXCEPTION 'use the dedicated reversal for this cash, check or foreign bank settlement'
            USING ERRCODE = 'check_violation';
    END IF;
    IF original.treasury_check_id IS NOT NULL THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.treasury.check:' || original.company_id::text || ':'
            || original.treasury_check_id::text, 0
        ));
        IF EXISTS (
            SELECT 1 FROM treasury_documents AS document
            JOIN journals AS bank_stage
              ON bank_stage.company_id = document.company_id
              AND bank_stage.treasury_document_id = document.id AND bank_stage.posted_at IS NOT NULL
            WHERE document.company_id = original.company_id
              AND document.scope_id = original.treasury_check_id
              AND document.kind IN ('check_presentment', 'check_clearance')
              AND NOT EXISTS (
                  SELECT 1 FROM journals AS reversal
                  WHERE reversal.company_id = bank_stage.company_id
                    AND reversal.reverses_id = bank_stage.id AND reversal.posted_at IS NOT NULL
              )
        ) THEN
            RAISE EXCEPTION 'a check return requires reversal of its bank stages'
                USING ERRCODE = 'check_violation';
        END IF;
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
