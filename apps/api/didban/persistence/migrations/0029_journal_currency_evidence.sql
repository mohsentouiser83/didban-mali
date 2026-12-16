-- D20: immutable currency evidence on journal revisions and lines.
ALTER TABLE journal_versions ADD COLUMN currency_code varchar(3);
ALTER TABLE journal_versions ADD COLUMN rate_effective_date date;
ALTER TABLE journal_versions ADD COLUMN rate_version integer;
ALTER TABLE journal_versions ADD COLUMN rate_irr numeric(30,10);
ALTER TABLE journal_versions ADD COLUMN rate_source varchar(120);
ALTER TABLE journal_versions ADD COLUMN original_currency_amount numeric(30,10);
ALTER TABLE journal_versions ADD CONSTRAINT journal_versions_currency_evidence_check CHECK (
    (currency_code IS NULL AND rate_effective_date IS NULL AND rate_version IS NULL
        AND rate_irr IS NULL AND rate_source IS NULL AND original_currency_amount IS NULL)
    OR (currency_code <> 'IRR' AND rate_effective_date IS NOT NULL AND rate_version >= 1
        AND rate_irr > 0 AND rate_source IS NOT NULL AND original_currency_amount IS NOT NULL)
);
ALTER TABLE journal_lines ADD COLUMN amount_currency numeric(30,10);
ALTER TABLE journal_lines ADD COLUMN currency_code varchar(3);
ALTER TABLE journal_lines ADD CONSTRAINT journal_lines_currency_evidence_check CHECK (
    (amount_currency IS NULL AND currency_code IS NULL)
    OR (amount_currency > 0 AND currency_code IS NOT NULL AND currency_code <> 'IRR')
);
