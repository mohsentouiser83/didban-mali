ALTER TABLE inventory_item_profiles
    ADD COLUMN tracks_serials boolean NOT NULL DEFAULT false,
    ADD CHECK (NOT tracks_serials OR (tracks_lots AND quantity_scale = 0));

CREATE INDEX inventory_movements_serial_history
    ON inventory_movements (company_id, item_id, lot_id, document_date)
    WHERE lot_id IS NOT NULL;

CREATE INDEX inventory_stock_balances_present_serial
    ON inventory_stock_balances (company_id, item_id, lot_id)
    WHERE lot_id IS NOT NULL AND quantity > 0;
