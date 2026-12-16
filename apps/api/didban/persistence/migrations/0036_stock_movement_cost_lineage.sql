-- Paired movements keep separate receipt fragments and preserve capitalized cost.
ALTER TABLE inventory_cost_layers
    DROP CONSTRAINT inventory_cost_layers_company_id_movement_id_key,
    ADD COLUMN movement_position integer NOT NULL DEFAULT 1 CHECK (movement_position > 0),
    ADD COLUMN fifo_root_layer_id uuid,
    ADD CONSTRAINT inventory_layer_movement_position UNIQUE (company_id, movement_id, movement_position),
    ADD CONSTRAINT inventory_layer_movement_origin UNIQUE (company_id, movement_id, origin_layer_id),
    ADD CONSTRAINT inventory_layer_fifo_root FOREIGN KEY (company_id, fifo_root_layer_id)
        REFERENCES inventory_cost_layers (company_id, id);

CREATE TABLE inventory_carried_landed_costs (
    company_id uuid NOT NULL,
    layer_id uuid NOT NULL,
    adjustment_id uuid NOT NULL,
    value_irr numeric NOT NULL CHECK (value_irr > 0 AND value_irr < 1e24 AND scale(value_irr) = 0),
    PRIMARY KEY (company_id, layer_id),
    FOREIGN KEY (company_id, layer_id) REFERENCES inventory_cost_layers (company_id, id),
    FOREIGN KEY (company_id, adjustment_id) REFERENCES inventory_layer_adjustments (company_id, id)
);

ALTER TABLE inventory_carried_landed_costs ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_carried_landed_costs FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_carried_landed_costs_company ON inventory_carried_landed_costs
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE inventory_landed_cost_consumptions
    DROP CONSTRAINT inventory_landed_cost_consump_company_id_layer_id_adjustme_fkey,
    ADD CONSTRAINT inventory_landed_cost_consumption_root
        FOREIGN KEY (company_id, adjustment_id) REFERENCES inventory_layer_adjustments (company_id, id);

CREATE FUNCTION didban_guard_moved_inventory_layer() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM inventory_movements AS inbound
        JOIN inventory_layer_consumptions AS issue
          ON issue.company_id = inbound.company_id AND issue.movement_id = inbound.counterpart_movement_id
          AND issue.layer_id = NEW.origin_layer_id
        JOIN inventory_cost_layers AS prior ON prior.company_id = issue.company_id AND prior.id = issue.layer_id
        WHERE inbound.company_id = NEW.company_id AND inbound.id = NEW.movement_id
          AND inbound.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND inbound.lot_id IS NOT DISTINCT FROM NEW.lot_id AND inbound.stock_state = NEW.stock_state
          AND NEW.fifo_root_layer_id = coalesce(prior.fifo_root_layer_id, prior.id)
          AND NEW.received_on = prior.received_on AND NEW.quantity = issue.quantity
          AND NEW.value_irr = issue.value_irr - coalesce((
              SELECT sum(value_irr) FROM inventory_landed_cost_consumptions
              WHERE company_id = issue.company_id AND movement_id = issue.movement_id
                AND layer_id = issue.layer_id
          ), 0)
    ) THEN
        RAISE EXCEPTION 'a moved layer must preserve its outgoing quantity, value and FIFO origin'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_moved_layer_guard BEFORE INSERT ON inventory_cost_layers
    FOR EACH ROW WHEN (NEW.fifo_root_layer_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_moved_inventory_layer();

CREATE FUNCTION didban_guard_carried_landed_cost() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM inventory_cost_layers AS layer JOIN inventory_movements AS inbound
          ON inbound.company_id = layer.company_id AND inbound.id = layer.movement_id
        JOIN inventory_landed_cost_consumptions AS spent
          ON spent.company_id = inbound.company_id AND spent.movement_id = inbound.counterpart_movement_id
          AND spent.layer_id = layer.origin_layer_id
        WHERE layer.company_id = NEW.company_id AND layer.id = NEW.layer_id
          AND layer.fifo_root_layer_id IS NOT NULL AND spent.adjustment_id = NEW.adjustment_id
          AND spent.value_irr = NEW.value_irr
    ) THEN
        RAISE EXCEPTION 'carried landed cost must match the outgoing layer share'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_carried_landed_cost_guard BEFORE INSERT ON inventory_carried_landed_costs
    FOR EACH ROW EXECUTE FUNCTION didban_guard_carried_landed_cost();

CREATE OR REPLACE FUNCTION didban_guard_landed_cost_consumption() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    capitalized numeric;
    issue_value numeric;
BEGIN
    SELECT CASE WHEN adjustment.layer_id = NEW.layer_id
           THEN adjustment.remaining_share_irr ELSE carried.value_irr END INTO capitalized
    FROM inventory_layer_adjustments AS adjustment
    JOIN inventory_movements AS move
      ON move.company_id = adjustment.company_id AND move.id = NEW.movement_id
    LEFT JOIN inventory_carried_landed_costs AS carried
      ON carried.company_id = adjustment.company_id AND carried.adjustment_id = adjustment.id
      AND carried.layer_id = NEW.layer_id
    WHERE adjustment.company_id = NEW.company_id AND adjustment.id = NEW.adjustment_id
      AND adjustment.adjustment_kind = 'landed_cost' AND adjustment.capitalized_quantity IS NOT NULL
      AND move.document_date >= adjustment.document_date
      AND move.movement_kind IN ('sales_issue', 'adjustment_out', 'transfer_out', 'quarantine', 'release')
    FOR UPDATE OF adjustment;

    SELECT value_irr INTO issue_value FROM inventory_layer_consumptions
    WHERE company_id = NEW.company_id AND movement_id = NEW.movement_id AND layer_id = NEW.layer_id;

    IF capitalized IS NULL OR issue_value IS NULL OR NEW.value_irr > issue_value
        OR NEW.value_irr + coalesce((
            SELECT sum(value_irr) FROM inventory_landed_cost_consumptions
            WHERE company_id = NEW.company_id AND adjustment_id = NEW.adjustment_id AND layer_id = NEW.layer_id
        ), 0) > capitalized
    THEN
        RAISE EXCEPTION 'an issue cannot consume more than its capitalized landed cost'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION didban_require_paired_inventory_layers() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    quantity_value numeric;
    carrying_value numeric;
BEGIN
    SELECT sum(layer.quantity), sum(layer.value_irr + coalesce(cost.value_irr, 0))
    INTO quantity_value, carrying_value
    FROM inventory_cost_layers AS layer LEFT JOIN inventory_carried_landed_costs AS cost
      ON cost.company_id = layer.company_id AND cost.layer_id = layer.id
    WHERE layer.company_id = NEW.company_id AND layer.movement_id = NEW.id
      AND layer.fifo_root_layer_id IS NOT NULL;
    IF (quantity_value, carrying_value) IS DISTINCT FROM (NEW.quantity, NEW.value_irr)
        OR NOT EXISTS (
            SELECT 1 FROM inventory_movements AS outbound
            WHERE outbound.company_id = NEW.company_id AND outbound.id = NEW.counterpart_movement_id
              AND (outbound.quantity, outbound.value_irr) = (NEW.quantity, NEW.value_irr)
              AND outbound.direction = 'out' AND outbound.item_id = NEW.item_id
              AND outbound.document_date = NEW.document_date
        )
    THEN
        RAISE EXCEPTION 'a paired movement must conserve the outgoing layers and their costs'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER inventory_paired_layers_guard
    AFTER INSERT ON inventory_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    WHEN (NEW.counterpart_movement_id IS NOT NULL) EXECUTE FUNCTION didban_require_paired_inventory_layers();

CREATE UNIQUE INDEX inventory_movement_one_counterpart
    ON inventory_movements (company_id, counterpart_movement_id)
    WHERE counterpart_movement_id IS NOT NULL;

CREATE FUNCTION didban_require_landed_cost_destination() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM inventory_movements
        WHERE company_id = NEW.company_id AND id = NEW.movement_id
          AND movement_kind IN ('transfer_out', 'quarantine', 'release')
    ) AND NOT EXISTS (
        SELECT 1 FROM inventory_movements AS inbound
        JOIN inventory_cost_layers AS layer
          ON layer.company_id = inbound.company_id AND layer.movement_id = inbound.id
          AND layer.origin_layer_id = NEW.layer_id
        JOIN inventory_carried_landed_costs AS cost
          ON cost.company_id = layer.company_id AND cost.layer_id = layer.id
        WHERE inbound.company_id = NEW.company_id AND inbound.counterpart_movement_id = NEW.movement_id
          AND cost.adjustment_id = NEW.adjustment_id AND cost.value_irr = NEW.value_irr
    ) THEN
        RAISE EXCEPTION 'a transfer or stock-state change must carry the full landed cost share'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER inventory_landed_cost_destination_guard
    AFTER INSERT ON inventory_landed_cost_consumptions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION didban_require_landed_cost_destination();

ALTER TABLE sales_dispatch_allocations DROP CONSTRAINT sales_dispatch_allocations_cost_irr_check;
ALTER TABLE sales_dispatch_allocations ADD CONSTRAINT sales_dispatch_allocations_cost_irr_check
    CHECK (cost_irr >= 0 AND cost_irr < 1e24 AND scale(cost_irr) = 0);

CREATE OR REPLACE FUNCTION didban_guard_sales_dispatch_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    issued_quantity numeric;
    issued_value numeric;
BEGIN
    SELECT sum(issue.quantity), sum(issue.value_irr) INTO issued_quantity, issued_value
    FROM sales_dispatch_lines AS line
    JOIN sales_dispatch_postings AS dispatch
      ON dispatch.company_id = line.company_id AND dispatch.dispatch_id = line.dispatch_id
    JOIN inventory_movements AS move
      ON move.company_id = line.company_id AND move.source_line_id = line.dispatch_line_id
      AND move.source_kind = 'sales_dispatch' AND move.source_document_id = dispatch.dispatch_id
      AND move.journal_id = dispatch.journal_id AND move.warehouse_id = dispatch.warehouse_id
      AND move.branch_id IS NOT DISTINCT FROM dispatch.branch_id
    JOIN inventory_layer_consumptions AS issue
      ON issue.company_id = move.company_id AND issue.movement_id = move.id
    JOIN inventory_cost_layers AS current
      ON current.company_id = issue.company_id AND current.id = issue.layer_id
    JOIN inventory_cost_layers AS root
      ON root.company_id = current.company_id AND root.id = coalesce(current.fifo_root_layer_id, current.id)
    JOIN inventory_movements AS receipt
      ON receipt.company_id = root.company_id AND receipt.id = root.movement_id
    JOIN purchase_receipt_layers AS registered
      ON registered.company_id = receipt.company_id AND registered.receipt_line_id = receipt.source_line_id
      AND registered.journal_id = receipt.journal_id
    WHERE line.company_id = NEW.company_id AND line.dispatch_line_id = NEW.dispatch_line_id
      AND receipt.movement_kind = 'purchase_receipt' AND receipt.source_line_id = NEW.receipt_line_id
      AND registered.item_id = line.item_id AND registered.document_date <= dispatch.document_date;

    IF (issued_quantity, issued_value) IS DISTINCT FROM (NEW.quantity, NEW.cost_irr) THEN
        RAISE EXCEPTION 'a sales issue requires an eligible receipt layer with matching FIFO evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
