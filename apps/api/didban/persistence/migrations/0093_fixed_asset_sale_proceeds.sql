ALTER TABLE fixed_asset_retirements
    ADD COLUMN proceeds_irr numeric NOT NULL DEFAULT 0
        CHECK (proceeds_irr >= 0 AND proceeds_irr < 1e24 AND scale(proceeds_irr) = 0),
    ADD COLUMN instrument_kind varchar(20)
        CHECK (instrument_kind IN ('cash_box', 'bank_account')),
    ADD COLUMN instrument_id uuid,
    ADD FOREIGN KEY (company_id, instrument_id, instrument_kind)
        REFERENCES master_data_records (company_id, id, kind),
    ADD CHECK (
        (proceeds_irr > 0 AND num_nonnulls(instrument_id, instrument_kind) = 2)
        OR (proceeds_irr = 0 AND num_nonnulls(instrument_id, instrument_kind) = 0)
    );
