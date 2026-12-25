-- An absent fee preserves the original evidence for existing settlements.
ALTER TABLE settlements ADD COLUMN bank_fee_irr numeric;
ALTER TABLE settlements ADD CONSTRAINT settlements_bank_fee CHECK (
    bank_fee_irr IS NULL OR (
        instrument_kind = 'bank_account' AND currency_code IS NULL
        AND bank_fee_irr >= 0 AND scale(bank_fee_irr) = 0
        AND (CASE direction WHEN 'receipt' THEN bank_fee_irr < amount_irr
             ELSE amount_irr + bank_fee_irr < 1e24 END)
    )
);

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
    IF source.direction = 'payment' THEN
        expected_total := expected_total + coalesce(source.bank_fee_irr, 0);
    END IF;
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

-- A transfer fee is a separate document with its own journal and approval.
ALTER TABLE treasury_documents ADD COLUMN transfer_id uuid;
ALTER TABLE treasury_documents
    ADD CONSTRAINT treasury_transfer_fee_source FOREIGN KEY (company_id, transfer_id)
        REFERENCES treasury_transfers (company_id, id),
    ADD CONSTRAINT treasury_transfer_fee_unique UNIQUE (company_id, transfer_id),
    ADD CONSTRAINT treasury_transfer_fee_kind CHECK (
        transfer_id IS NULL OR (
            kind = 'bank_fee' AND payload->>'amount_irr' IS NOT NULL
            AND payload->>'amount_irr' ~ '^[1-9][0-9]{0,23}$'
        )
    );
