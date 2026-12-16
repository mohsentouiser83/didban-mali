-- Freeze the quantity supporting the amount capitalized by each landed cost.
-- Earlier versions stopped issues from adjusted layers, so their remaining
-- quantity is the quantity on which the adjustment was capitalized.
ALTER TABLE inventory_layer_adjustments
    ADD COLUMN capitalized_quantity numeric
        CHECK (capitalized_quantity > 0 AND capitalized_quantity < 1e18
               AND scale(capitalized_quantity) <= 6),
    ADD CONSTRAINT inventory_adjustment_layer_identity UNIQUE (company_id, layer_id, id);

ALTER TABLE inventory_layer_adjustments NO FORCE ROW LEVEL SECURITY;
ALTER TABLE inventory_cost_layers NO FORCE ROW LEVEL SECURITY;
ALTER TABLE inventory_layer_consumptions NO FORCE ROW LEVEL SECURITY;

WITH layer_usage AS (
    SELECT company_id, layer_id, sum(quantity) AS quantity
    FROM inventory_layer_consumptions
    GROUP BY company_id, layer_id
)
UPDATE inventory_layer_adjustments AS adjustment
SET capitalized_quantity = layer.quantity - coalesce(usage.quantity, 0)
FROM inventory_cost_layers AS layer
LEFT JOIN layer_usage AS usage ON usage.company_id = layer.company_id AND usage.layer_id = layer.id
WHERE adjustment.company_id = layer.company_id AND adjustment.layer_id = layer.id
  AND adjustment.adjustment_kind = 'landed_cost' AND adjustment.remaining_share_irr > 0
  AND layer.quantity > coalesce(usage.quantity, 0);

ALTER TABLE inventory_layer_consumptions FORCE ROW LEVEL SECURITY;
ALTER TABLE inventory_cost_layers FORCE ROW LEVEL SECURITY;
ALTER TABLE inventory_layer_adjustments FORCE ROW LEVEL SECURITY;

CREATE TABLE inventory_landed_cost_consumptions (
    company_id uuid NOT NULL,
    movement_id uuid NOT NULL,
    layer_id uuid NOT NULL,
    adjustment_id uuid NOT NULL,
    value_irr numeric NOT NULL CHECK (value_irr > 0 AND value_irr < 1e24 AND scale(value_irr) = 0),
    PRIMARY KEY (company_id, movement_id, layer_id, adjustment_id),
    FOREIGN KEY (company_id, movement_id, layer_id)
        REFERENCES inventory_layer_consumptions (company_id, movement_id, layer_id),
    FOREIGN KEY (company_id, layer_id, adjustment_id)
        REFERENCES inventory_layer_adjustments (company_id, layer_id, id)
);

CREATE INDEX inventory_landed_cost_consumptions_adjustment
    ON inventory_landed_cost_consumptions (company_id, adjustment_id);

ALTER TABLE inventory_landed_cost_consumptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_landed_cost_consumptions FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_landed_cost_consumptions_company ON inventory_landed_cost_consumptions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_landed_cost_consumption() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    capitalized numeric;
    issue_value numeric;
BEGIN
    SELECT adjustment.remaining_share_irr INTO capitalized
    FROM inventory_layer_adjustments AS adjustment
    JOIN inventory_movements AS move
      ON move.company_id = adjustment.company_id AND move.id = NEW.movement_id
    WHERE adjustment.company_id = NEW.company_id AND adjustment.id = NEW.adjustment_id
      AND adjustment.layer_id = NEW.layer_id AND adjustment.adjustment_kind = 'landed_cost'
      AND adjustment.capitalized_quantity IS NOT NULL
      AND move.document_date >= adjustment.document_date
      AND move.movement_kind IN ('sales_issue', 'adjustment_out')
    FOR UPDATE OF adjustment;

    SELECT value_irr INTO issue_value FROM inventory_layer_consumptions
    WHERE company_id = NEW.company_id AND movement_id = NEW.movement_id AND layer_id = NEW.layer_id;

    IF capitalized IS NULL OR issue_value IS NULL
        OR NEW.value_irr + coalesce((
            SELECT sum(value_irr) FROM inventory_landed_cost_consumptions
            WHERE company_id = NEW.company_id AND adjustment_id = NEW.adjustment_id
        ), 0) > capitalized
        OR NEW.value_irr + coalesce((
            SELECT sum(value_irr) FROM inventory_landed_cost_consumptions
            WHERE company_id = NEW.company_id AND layer_id = NEW.layer_id
              AND movement_id = NEW.movement_id
        ), 0) > issue_value
    THEN
        RAISE EXCEPTION 'an issue cannot consume more than its capitalized landed cost'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_landed_cost_consumption_guard
    BEFORE INSERT ON inventory_landed_cost_consumptions FOR EACH ROW
    EXECUTE FUNCTION didban_guard_landed_cost_consumption();
