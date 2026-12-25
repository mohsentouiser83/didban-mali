-- Keep the existing commercial chart and journal snapshots valid.
ALTER TABLE chart_accounts
    DROP CONSTRAINT chart_accounts_code_shape,
    ALTER COLUMN code TYPE varchar(6),
    ADD CONSTRAINT chart_accounts_code_shape CHECK (
        (level = 'group' AND code ~ '^[1-9][0-9]?$')
        OR (level = 'general' AND code ~ '^[1-9][0-9]{2,3}$' AND right(code, 2) <> '00')
        OR (level = 'subsidiary' AND code ~ '^[1-9][0-9]{4,5}$' AND right(code, 2) <> '00')
    ),
    DROP CONSTRAINT chart_accounts_detail1_type_check,
    ADD CONSTRAINT chart_accounts_detail1_type_check CHECK (
        detail1_type IN ('counterparty', 'bank_account', 'cash_box', 'employee')
        OR (detail1_type = 'any' AND NOT detail1_required AND detail2_type IS NULL)
    );

ALTER TABLE journal_lines
    DROP CONSTRAINT journal_lines_account_code_check,
    ALTER COLUMN account_code TYPE varchar(6),
    ADD CONSTRAINT journal_lines_account_code_check CHECK (account_code ~ '^[1-9][0-9]{4,5}$');
