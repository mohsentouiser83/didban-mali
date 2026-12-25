ALTER TABLE counterparty_commercial_profiles
    DROP CONSTRAINT counterparty_commercial_profiles_role_check,
    ADD CONSTRAINT counterparty_commercial_profiles_role_check
        CHECK (role IN ('customer', 'supplier', 'both', 'employee'));
