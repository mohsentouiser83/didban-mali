ALTER TABLE trade_document_lines ADD COLUMN lot_id uuid;
ALTER TABLE trade_document_lines ADD FOREIGN KEY (company_id, lot_id)
    REFERENCES inventory_lots (company_id, id);
ALTER TABLE trade_document_lines ADD CHECK (lot_id IS NULL OR document_type = 'movement');

CREATE FUNCTION didban_guard_trade_movement_lot() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM trade_document_lines AS line
        WHERE line.company_id = NEW.company_id AND line.id = NEW.source_line_id
          AND line.document_id = NEW.source_document_id
          AND line.lot_id IS DISTINCT FROM NEW.lot_id
    ) THEN
        RAISE EXCEPTION 'the stock movement must use the lot of its source document line'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_movements_trade_lot_guard BEFORE INSERT ON inventory_movements
    FOR EACH ROW WHEN (NEW.movement_kind IN ('purchase_receipt', 'sales_issue'))
    EXECUTE FUNCTION didban_guard_trade_movement_lot();
