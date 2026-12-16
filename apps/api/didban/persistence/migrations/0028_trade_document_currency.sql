-- D20: store original currency and the exact rate evidence on trade documents.
ALTER TABLE trade_documents ADD COLUMN currency_code varchar(3);
ALTER TABLE trade_documents ADD COLUMN rate_effective_date date;
ALTER TABLE trade_documents ADD COLUMN rate_version integer;
ALTER TABLE trade_documents ADD COLUMN rate_irr numeric(30,10);
ALTER TABLE trade_documents ADD COLUMN rate_source varchar(120);
ALTER TABLE trade_documents ADD CONSTRAINT trade_documents_currency_rate_fields CHECK (
    (currency_code IS NULL AND rate_effective_date IS NULL AND rate_version IS NULL
        AND rate_irr IS NULL AND rate_source IS NULL)
    OR (document_type = 'invoice' AND currency_code <> 'IRR'
        AND rate_effective_date IS NOT NULL AND rate_version >= 1
        AND rate_irr > 0 AND rate_source IS NOT NULL)
);
ALTER TABLE trade_documents ADD COLUMN original_currency_amount numeric(30,10);
ALTER TABLE trade_document_lines ADD COLUMN unit_price_currency numeric(30,10);
ALTER TABLE trade_document_lines ADD CONSTRAINT trade_document_lines_currency_price_check CHECK (
    unit_price_currency IS NULL OR unit_price_currency >= 0
);
