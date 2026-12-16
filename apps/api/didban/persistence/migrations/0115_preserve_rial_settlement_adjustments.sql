ALTER TABLE settlement_adjustments DROP CONSTRAINT settlement_adjustments_check;
ALTER TABLE settlement_adjustments ADD CONSTRAINT settlement_adjustments_original_currency CHECK (
    original_amount IS NULL
    OR (original_amount > 0 AND original_amount < 1e20 AND scale(original_amount) <= 10
        AND direction IN ('refund', 'offset'))
);
