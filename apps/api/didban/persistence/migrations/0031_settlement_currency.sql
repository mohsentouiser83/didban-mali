-- D20: original-currency settlement allocations and exchange differences.
ALTER TABLE settlements ADD COLUMN currency_code varchar(3);
ALTER TABLE settlements ADD COLUMN original_amount numeric(30,10);
ALTER TABLE settlements ADD COLUMN settlement_rate_irr numeric(30,10);
ALTER TABLE settlements ADD COLUMN settlement_rate_effective_date date;
ALTER TABLE settlements ADD COLUMN settlement_rate_version integer;
ALTER TABLE settlements ADD COLUMN settlement_rate_source varchar(120);
ALTER TABLE settlements ADD CONSTRAINT settlements_currency_evidence_check CHECK (
    (currency_code IS NULL AND original_amount IS NULL AND settlement_rate_irr IS NULL
        AND settlement_rate_effective_date IS NULL AND settlement_rate_version IS NULL
        AND settlement_rate_source IS NULL)
    OR (currency_code <> 'IRR' AND original_amount > 0 AND settlement_rate_irr > 0
        AND settlement_rate_effective_date IS NOT NULL AND settlement_rate_version >= 1
        AND settlement_rate_source IS NOT NULL)
);
ALTER TABLE settlement_allocations ADD COLUMN original_amount numeric(30,10);
ALTER TABLE settlement_allocations ADD COLUMN carrying_rate_irr numeric(30,10);
ALTER TABLE settlement_allocations ADD COLUMN settlement_rate_irr numeric(30,10);
ALTER TABLE settlement_allocations ADD COLUMN exchange_difference_irr numeric(26,0);
ALTER TABLE settlement_allocations ADD CONSTRAINT settlement_allocation_fx_check CHECK (
    (original_amount IS NULL AND carrying_rate_irr IS NULL
        AND settlement_rate_irr IS NULL AND exchange_difference_irr IS NULL)
    OR (original_amount > 0 AND carrying_rate_irr > 0 AND settlement_rate_irr > 0
        AND exchange_difference_irr IS NOT NULL)
);
