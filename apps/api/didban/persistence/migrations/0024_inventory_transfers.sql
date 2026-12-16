-- D39: inter-warehouse transfer and stock in transit.
-- Transfer planning and posting use the shared inventory ledger. A source issue
-- and destination receipt are one atomic operation and preserve layer cost/order.

ALTER TABLE inventory_movements DROP CONSTRAINT inventory_movements_stock_state_check;
ALTER TABLE inventory_movements ADD CONSTRAINT inventory_movements_stock_state_check
    CHECK (stock_state IN ('available', 'in_transit', 'quarantined'));
ALTER TABLE inventory_cost_layers DROP CONSTRAINT inventory_cost_layers_stock_state_check;
ALTER TABLE inventory_cost_layers ADD CONSTRAINT inventory_cost_layers_stock_state_check
    CHECK (stock_state IN ('available', 'in_transit', 'quarantined'));
ALTER TABLE inventory_stock_balances DROP CONSTRAINT inventory_stock_balances_stock_state_check;
ALTER TABLE inventory_stock_balances ADD CONSTRAINT inventory_stock_balances_stock_state_check
    CHECK (stock_state IN ('available', 'in_transit', 'quarantined'));

ALTER TABLE inventory_movements DROP CONSTRAINT inventory_movements_check;
ALTER TABLE inventory_movements ADD CONSTRAINT inventory_movements_check CHECK (
    (movement_kind IN ('opening', 'purchase_receipt', 'sales_return', 'transfer_in', 'adjustment_in')
        AND direction = 'in')
    OR (movement_kind IN ('purchase_return', 'sales_issue', 'transfer_out', 'adjustment_out')
        AND direction = 'out')
    OR movement_kind IN ('quarantine', 'release')
);

CREATE INDEX inventory_movements_transit
    ON inventory_movements (company_id, warehouse_id, stock_state, document_date)
    WHERE stock_state = 'in_transit';
