ALTER TABLE settlements DROP CONSTRAINT settlements_company_id_instrument_id_instrument_kind_fkey;
ALTER TABLE settlements DROP CONSTRAINT settlements_instrument_kind_check;
ALTER TABLE settlements
    ADD COLUMN bank_or_cash_id uuid GENERATED ALWAYS AS (
        CASE WHEN instrument_kind IN ('bank_account', 'cash_box') THEN instrument_id END
    ) STORED,
    ADD COLUMN treasury_channel_id uuid GENERATED ALWAYS AS (
        CASE WHEN instrument_kind = 'payment_channel' THEN instrument_id END
    ) STORED,
    ADD CONSTRAINT settlements_instrument_kind_check CHECK (
        instrument_kind IN ('cash_box', 'bank_account')
        OR (instrument_kind = 'payment_channel' AND direction = 'receipt')
    ),
    ADD FOREIGN KEY (company_id, bank_or_cash_id, instrument_kind)
        REFERENCES master_data_records(company_id, id, kind),
    ADD FOREIGN KEY (company_id, treasury_channel_id) REFERENCES treasury_channels(company_id, id);

CREATE FUNCTION didban_require_settlement_channel_receipt() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source settlements%ROWTYPE;
BEGIN
    SELECT * INTO source FROM settlements
    WHERE company_id = NEW.company_id AND id = NEW.settlement_id;
    IF source.treasury_channel_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM treasury_channel_receipts AS receipt
        WHERE receipt.company_id = NEW.company_id
          AND receipt.journal_id = NEW.journal_id
          AND receipt.channel_id = source.treasury_channel_id
          AND receipt.reference = source.reference
          AND receipt.amount_irr = source.amount_irr
    ) THEN
        RAISE EXCEPTION 'channel settlement requires the exact channel receipt'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER settlement_postings_require_channel_receipt
    AFTER INSERT ON settlement_postings DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION didban_require_settlement_channel_receipt();
