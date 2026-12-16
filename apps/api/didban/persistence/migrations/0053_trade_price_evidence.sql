ALTER TABLE commercial_price_rules ADD UNIQUE (company_id, item_id, id);
ALTER TABLE trade_order_lines ADD COLUMN price_rule_id uuid;
ALTER TABLE trade_order_lines ADD FOREIGN KEY (company_id, item_id, price_rule_id)
    REFERENCES commercial_price_rules (company_id, item_id, id);

CREATE FUNCTION didban_guard_order_price_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_orders AS orders
        JOIN commercial_price_rules AS rule
          ON rule.company_id = orders.company_id AND rule.id = NEW.price_rule_id
        WHERE orders.company_id = NEW.company_id AND orders.id = NEW.order_id
          AND orders.kind = 'sale' AND rule.item_id = NEW.item_id AND rule.status = 'active'
          AND rule.min_quantity <= NEW.quantity AND rule.unit_price_irr = NEW.unit_price_irr
          AND rule.valid_from <= orders.order_date
          AND (rule.valid_to IS NULL OR rule.valid_to >= orders.order_date)
    ) THEN
        RAISE EXCEPTION 'a sales order price must match its effective price evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trade_order_lines_price_evidence_guard BEFORE INSERT ON trade_order_lines
    FOR EACH ROW WHEN (NEW.price_rule_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_order_price_evidence();
