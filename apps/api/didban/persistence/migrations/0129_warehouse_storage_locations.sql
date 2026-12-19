-- A storage location is an independently managed stock warehouse beneath a root warehouse.
ALTER TABLE master_data_records ADD COLUMN parent_warehouse_id uuid;
ALTER TABLE master_data_records ADD CONSTRAINT master_warehouse_location_parent_fk
    FOREIGN KEY (company_id, parent_warehouse_id) REFERENCES master_data_records (company_id, id);
ALTER TABLE master_data_records ADD CONSTRAINT master_warehouse_location_kind
    CHECK (parent_warehouse_id IS NULL OR (kind = 'warehouse' AND parent_warehouse_id <> id));
CREATE INDEX master_warehouse_locations_parent ON master_data_records (company_id, parent_warehouse_id)
    WHERE parent_warehouse_id IS NOT NULL;

CREATE FUNCTION didban_guard_warehouse_location() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent master_data_records%ROWTYPE;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.parent_warehouse_id IS DISTINCT FROM OLD.parent_warehouse_id THEN
            RAISE EXCEPTION 'warehouse location parent is immutable' USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.branch_id IS DISTINCT FROM OLD.branch_id AND (
            OLD.parent_warehouse_id IS NOT NULL OR EXISTS (SELECT 1 FROM master_data_records AS child
                WHERE child.company_id = OLD.company_id AND child.parent_warehouse_id = OLD.id)
        ) THEN RAISE EXCEPTION 'warehouse hierarchy branch is immutable' USING ERRCODE = 'check_violation';
        END IF;
        IF OLD.is_active AND NOT NEW.is_active THEN
            IF EXISTS (SELECT 1 FROM master_data_records AS child WHERE child.company_id = OLD.company_id
                AND child.parent_warehouse_id = OLD.id AND child.is_active) THEN
                RAISE EXCEPTION 'archive active storage locations first' USING ERRCODE = 'check_violation';
            END IF;
            IF OLD.parent_warehouse_id IS NOT NULL AND EXISTS (SELECT 1 FROM inventory_stock_balances AS balance
                WHERE balance.company_id = OLD.company_id AND balance.warehouse_id = OLD.id
                    AND (balance.quantity <> 0 OR balance.value_irr <> 0)) THEN
                RAISE EXCEPTION 'storage location still holds inventory' USING ERRCODE = 'check_violation';
            END IF;
        END IF;
    END IF;
    IF NEW.parent_warehouse_id IS NOT NULL THEN
        SELECT * INTO parent FROM master_data_records WHERE company_id = NEW.company_id
            AND id = NEW.parent_warehouse_id FOR SHARE;
        IF NOT FOUND OR parent.kind <> 'warehouse' OR parent.parent_warehouse_id IS NOT NULL
            OR parent.branch_id IS DISTINCT FROM NEW.branch_id OR (NEW.is_active AND NOT parent.is_active)
        THEN RAISE EXCEPTION 'select active root warehouse in same branch' USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER master_warehouse_location_guard BEFORE INSERT OR UPDATE OF parent_warehouse_id, branch_id, is_active
ON master_data_records FOR EACH ROW WHEN (NEW.kind = 'warehouse' OR NEW.parent_warehouse_id IS NOT NULL)
EXECUTE FUNCTION didban_guard_warehouse_location();
