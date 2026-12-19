-- A physically delivered transit layer retains its original FIFO root and its new debit witness.
ALTER TABLE inventory_cost_layers ADD COLUMN accounting_movement_id uuid;
ALTER TABLE inventory_cost_layers ADD CONSTRAINT inventory_layer_accounting_movement
    FOREIGN KEY (company_id, accounting_movement_id) REFERENCES inventory_movements (company_id, id);

CREATE FUNCTION didban_guard_purchase_transit_arrival() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb;
BEGIN
    SELECT revision.operation INTO op FROM journals AS journal
    JOIN journal_versions AS revision ON revision.company_id = journal.company_id
        AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
        AND journal.posted_at IS NOT NULL AND revision.document_date = NEW.document_date
        AND revision.branch_id IS NOT DISTINCT FROM NEW.branch_id;
    IF op->>'workflow' IS DISTINCT FROM 'purchase_transit_arrival'
        OR NEW.source_document_id IS DISTINCT FROM (op->>'arrival_id')::uuid
        OR NEW.source_line_id IS DISTINCT FROM NEW.source_document_id
        OR NEW.warehouse_id IS DISTINCT FROM (op->>'warehouse_id')::uuid
        OR NEW.item_id IS DISTINCT FROM (op->>'item_id')::uuid
        OR NEW.lot_id IS DISTINCT FROM (op->>'lot_id')::uuid
        OR NEW.quantity IS DISTINCT FROM (op->>'quantity')::numeric
        OR NEW.value_irr IS DISTINCT FROM (op->>'value_irr')::numeric
        OR NEW.ownership <> 'owned'
        OR NOT ((NEW.direction = 'out' AND NEW.movement_kind = 'transfer_out' AND NEW.stock_state = 'in_transit')
            OR (NEW.direction = 'in' AND NEW.movement_kind = 'transfer_in' AND NEW.stock_state = 'available'))
    THEN RAISE EXCEPTION 'purchase arrival must match its approved journal' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER inventory_purchase_transit_arrival_guard BEFORE INSERT ON inventory_movements
FOR EACH ROW WHEN (NEW.source_kind = 'purchase_transit_arrival')
EXECUTE FUNCTION didban_guard_purchase_transit_arrival();

CREATE FUNCTION didban_require_purchase_transit_arrival() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb; moves integer; debit_total numeric; credit_total numeric;
BEGIN
    SELECT operation INTO op FROM journal_versions WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version;
    IF op->>'workflow' IS DISTINCT FROM 'purchase_transit_arrival' THEN RETURN NULL; END IF;
    SELECT count(*) INTO moves FROM inventory_movements WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND source_kind = 'purchase_transit_arrival';
    SELECT coalesce(sum(amount_irr) FILTER (WHERE side = 'debit' AND account_id::text = op->>'inventory_account_id'), 0),
        coalesce(sum(amount_irr) FILTER (WHERE side = 'credit' AND account_id::text = op->>'transit_account_id'), 0)
        INTO debit_total, credit_total FROM journal_lines WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version AND NOT is_replacement;
    IF moves <> 2 OR debit_total <= 0 OR debit_total <> credit_total
        OR debit_total <> (op->>'value_irr')::numeric
    THEN RAISE EXCEPTION 'purchase arrival journal requires matching stock and inventory reclassification' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER journals_require_purchase_transit_arrival AFTER UPDATE ON journals
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
EXECUTE FUNCTION didban_require_purchase_transit_arrival();

CREATE FUNCTION didban_guard_purchase_transit_layer() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prior_anchor uuid; source_type text;
BEGIN
    SELECT source_kind INTO source_type FROM inventory_movements
    WHERE company_id = NEW.company_id AND id = NEW.movement_id;
    IF NEW.origin_layer_id IS NOT NULL THEN
        SELECT accounting_movement_id INTO prior_anchor FROM inventory_cost_layers
        WHERE company_id = NEW.company_id AND id = NEW.origin_layer_id;
    END IF;
    IF source_type = 'purchase_transit_arrival' THEN prior_anchor = NEW.movement_id; END IF;
    IF NEW.accounting_movement_id IS DISTINCT FROM prior_anchor THEN
      RAISE EXCEPTION 'stock debit witness must follow its acquisition lineage' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER inventory_layer_accounting_movement_guard BEFORE INSERT ON inventory_cost_layers
FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_transit_layer();
