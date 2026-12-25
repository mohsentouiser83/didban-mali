ALTER TABLE trade_document_lines
    ADD COLUMN unit_discount numeric
    CHECK (unit_discount IS NULL OR (unit_discount > 0 AND document_type = 'invoice'));
