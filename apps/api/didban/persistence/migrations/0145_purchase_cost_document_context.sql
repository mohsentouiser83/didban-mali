ALTER TABLE purchase_cost_documents ADD COLUMN source_document_id uuid;
ALTER TABLE purchase_cost_documents ADD FOREIGN KEY (company_id, source_document_id)
    REFERENCES trade_documents (company_id, id);
CREATE INDEX purchase_cost_document_source_idx ON purchase_cost_documents (company_id, source_document_id);
CREATE FUNCTION didban_guard_purchase_cost_context() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.source_document_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM trade_documents doc JOIN trade_orders ordered
            ON ordered.company_id = doc.company_id AND ordered.id = doc.order_id
        WHERE doc.company_id = NEW.company_id AND doc.id = NEW.source_document_id
            AND ordered.kind = 'purchase' AND NOT ordered.is_service AND doc.warehouse_id IS NOT NULL
            AND doc.branch_id IS NOT DISTINCT FROM NEW.branch_id
    ) THEN
        RAISE EXCEPTION 'purchase cost context must have a matching purchase invoice or receipt branch'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER purchase_cost_context_guard BEFORE INSERT ON purchase_cost_documents
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_cost_context();
