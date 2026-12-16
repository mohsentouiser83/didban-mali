-- D20: original-currency carrying evidence on receivables and payables.
ALTER TABLE sales_invoice_receivables ADD COLUMN currency_code varchar(3);
ALTER TABLE sales_invoice_receivables ADD COLUMN original_amount numeric(30,10);
ALTER TABLE sales_invoice_receivables ADD COLUMN carrying_rate_irr numeric(30,10);
ALTER TABLE sales_invoice_receivables ADD COLUMN rate_effective_date date;
ALTER TABLE sales_invoice_receivables ADD COLUMN rate_version integer;
ALTER TABLE sales_invoice_receivables ADD COLUMN rate_source varchar(120);
ALTER TABLE sales_invoice_receivables ADD CONSTRAINT sales_receivable_currency_evidence_check CHECK (
    (currency_code IS NULL AND original_amount IS NULL AND carrying_rate_irr IS NULL
        AND rate_effective_date IS NULL AND rate_version IS NULL AND rate_source IS NULL)
    OR (currency_code <> 'IRR' AND original_amount > 0 AND carrying_rate_irr > 0
        AND rate_effective_date IS NOT NULL AND rate_version >= 1 AND rate_source IS NOT NULL)
);
ALTER TABLE purchase_invoice_payables ADD COLUMN currency_code varchar(3);
ALTER TABLE purchase_invoice_payables ADD COLUMN original_amount numeric(30,10);
ALTER TABLE purchase_invoice_payables ADD COLUMN carrying_rate_irr numeric(30,10);
ALTER TABLE purchase_invoice_payables ADD COLUMN rate_effective_date date;
ALTER TABLE purchase_invoice_payables ADD COLUMN rate_version integer;
ALTER TABLE purchase_invoice_payables ADD COLUMN rate_source varchar(120);
ALTER TABLE purchase_invoice_payables ADD CONSTRAINT purchase_payable_currency_evidence_check CHECK (
    (currency_code IS NULL AND original_amount IS NULL AND carrying_rate_irr IS NULL
        AND rate_effective_date IS NULL AND rate_version IS NULL AND rate_source IS NULL)
    OR (currency_code <> 'IRR' AND original_amount > 0 AND carrying_rate_irr > 0
        AND rate_effective_date IS NOT NULL AND rate_version >= 1 AND rate_source IS NOT NULL)
);
