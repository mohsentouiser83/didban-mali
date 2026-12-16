ALTER TABLE settlements
    DROP CONSTRAINT settlements_check,
    DROP CONSTRAINT settlements_check1,
    ADD CONSTRAINT settlements_order_payment CHECK (
        purchase_order_id IS NULL OR (
            direction = 'payment' AND instrument_kind IN ('cash_box', 'bank_account')
        )
    ),
    ADD CONSTRAINT settlements_order_receipt CHECK (
        sales_order_id IS NULL OR (
            direction = 'receipt' AND instrument_kind IN ('cash_box', 'bank_account')
            AND purchase_order_id IS NULL
        )
    );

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
            OR (settlement.currency_code IS NOT NULL
                AND (NEW.advance_irr = 0
                    OR num_nonnulls(settlement.purchase_order_id, settlement.sales_order_id) = 1)
                AND NEW.advance_irr = settlement.settlement_rate_irr *
                    coalesce((revision.operation->>'advance_original_amount')::numeric, 0)
                AND EXISTS (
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

CREATE FUNCTION didban_guard_rial_advance_application() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM settlements
        WHERE company_id = NEW.company_id AND id = NEW.settlement_id
          AND currency_code IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'a foreign advance requires historical-rate recognition at fulfillment'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER advance_application_requires_rial_settlement
    BEFORE INSERT ON advance_applications
    FOR EACH ROW EXECUTE FUNCTION didban_guard_rial_advance_application();

CREATE OR REPLACE FUNCTION didban_require_settlement_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source settlements%ROWTYPE;
    allocated numeric;
    advance numeric;
    advance_original numeric;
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
    SELECT allocated_irr, advance_irr INTO allocated, advance FROM settlement_postings
    WHERE company_id = NEW.company_id AND settlement_id = NEW.settlement_id AND journal_id = NEW.id;

    SELECT coalesce(sum(amount_irr), 0), coalesce(sum(original_amount), 0),
           coalesce(sum(exchange_difference_irr) FILTER (WHERE exchange_difference_irr > 0), 0),
          -coalesce(sum(exchange_difference_irr) FILTER (WHERE exchange_difference_irr < 0), 0)
    INTO allocation_total, original_total, gains, losses
    FROM settlement_allocations WHERE company_id = NEW.company_id AND settlement_id = NEW.settlement_id;

    expected_total := source.amount_irr;
    IF source.currency_code IS NOT NULL THEN
        advance_original := source.original_amount - original_total;
        IF advance_original < 0
            OR advance IS DISTINCT FROM advance_original * source.settlement_rate_irr
            OR gains - losses <> (CASE source.direction
                WHEN 'receipt' THEN source.amount_irr - advance - allocated
                ELSE allocated + advance - source.amount_irr END)
        THEN
            RAISE EXCEPTION 'a foreign settlement requires its exact allocations, historical advance and exchange difference'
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
