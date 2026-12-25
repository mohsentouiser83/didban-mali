ALTER TABLE master_data_records
    ADD COLUMN bank_account_number varchar(80),
    ADD COLUMN bank_iban varchar(34),
    ADD COLUMN bank_account_type varchar(12),
    ADD CONSTRAINT master_data_bank_details_only_for_bank CHECK (
        kind = 'bank_account' OR (
            bank_account_number IS NULL AND bank_iban IS NULL AND bank_account_type IS NULL
        )
    ),
    ADD CONSTRAINT master_data_bank_account_type_values CHECK (
        bank_account_type IN ('current', 'savings', 'deposit', 'other')
    ),
    ADD CONSTRAINT master_data_bank_iban_shape CHECK (
        bank_iban ~ '^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$'
    );
