-- Each branch-transfer stage is an approved journal and an exact paired stock movement.
CREATE FUNCTION didban_guard_branch_transfer_movement() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    op jsonb;
    stage text;
    expected_branch uuid;
    expected_warehouse uuid;
    expected_state text;
BEGIN
    SELECT revision.operation INTO op FROM journals AS journal
    JOIN journal_versions AS revision ON revision.company_id = journal.company_id
        AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
        AND journal.posted_at IS NOT NULL AND revision.document_date = NEW.document_date
        AND revision.branch_id::text = CASE WHEN revision.operation->>'stage' IN ('dispatch', 'loss')
            THEN revision.operation->>'source_branch_id' ELSE revision.operation->>'destination_branch_id' END;
    stage := op->>'stage';
    IF stage = 'dispatch' THEN
        expected_branch := (op->>'source_branch_id')::uuid;
        expected_warehouse := (CASE WHEN NEW.direction = 'out' THEN op->>'source_warehouse_id' ELSE op->>'destination_warehouse_id' END)::uuid;
        expected_state := CASE WHEN NEW.direction = 'out' THEN 'available' ELSE 'in_transit' END;
    ELSIF stage = 'receipt' THEN
        expected_branch := (CASE WHEN NEW.direction = 'out' THEN op->>'source_branch_id' ELSE op->>'destination_branch_id' END)::uuid;
        expected_warehouse := (op->>'destination_warehouse_id')::uuid;
        expected_state := CASE WHEN NEW.direction = 'out' THEN 'in_transit' ELSE 'available' END;
    ELSIF stage = 'loss' THEN
        expected_branch := (op->>'source_branch_id')::uuid;
        expected_warehouse := (op->>'destination_warehouse_id')::uuid;
        expected_state := 'in_transit';
    END IF;
    IF op IS NULL OR op->>'workflow' IS DISTINCT FROM 'inventory_branch_transfer'
       OR NEW.source_kind IS DISTINCT FROM 'branch_transfer_' || stage
       OR NEW.source_document_id IS DISTINCT FROM (op->>'transfer_id')::uuid
       OR NEW.source_line_id IS DISTINCT FROM NEW.source_document_id
       OR NEW.item_id IS DISTINCT FROM (op->>'item_id')::uuid
       OR NEW.lot_id IS DISTINCT FROM (op->>'lot_id')::uuid
       OR NEW.branch_id IS DISTINCT FROM expected_branch
       OR NEW.warehouse_id IS DISTINCT FROM expected_warehouse
       OR NEW.stock_state IS DISTINCT FROM expected_state
       OR NEW.quantity IS DISTINCT FROM (op->>'quantity')::numeric
       OR NEW.value_irr IS DISTINCT FROM (op->>'value_irr')::numeric
       OR NEW.ownership <> 'owned'
       OR (stage = 'loss' AND NEW.direction <> 'out')
       OR NEW.movement_kind IS DISTINCT FROM (CASE WHEN stage = 'loss' THEN 'adjustment_out' WHEN NEW.direction = 'out' THEN 'transfer_out' ELSE 'transfer_in' END)
    THEN
       RAISE EXCEPTION 'branch transfer movement must match the approved branch journal' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_branch_transfer_movement_guard BEFORE INSERT ON inventory_movements
FOR EACH ROW WHEN (NEW.source_kind IN ('branch_transfer_dispatch', 'branch_transfer_receipt', 'branch_transfer_loss'))
EXECUTE FUNCTION didban_guard_branch_transfer_movement();

CREATE FUNCTION didban_require_branch_transfer_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    op jsonb;
    stage text;
    move_count integer;
    debit_total numeric;
    credit_total numeric;
    closed_quantity numeric;
    closed_value numeric;
BEGIN
    SELECT operation INTO op FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    IF op->>'workflow' IS DISTINCT FROM 'inventory_branch_transfer' THEN RETURN NULL; END IF;
    stage := op->>'stage';
    SELECT count(*) INTO move_count FROM inventory_movements WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND source_kind = 'branch_transfer_' || stage;
    SELECT coalesce(sum(amount_irr) FILTER (WHERE side = 'debit'), 0),
           coalesce(sum(amount_irr) FILTER (WHERE side = 'credit'), 0)
        INTO debit_total, credit_total FROM journal_lines WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version AND NOT is_replacement;
    IF stage NOT IN ('dispatch', 'receipt', 'loss') OR move_count <> (CASE WHEN stage = 'loss' THEN 1 ELSE 2 END)
       OR debit_total <= 0 OR debit_total <> credit_total OR debit_total <> (op->>'value_irr')::numeric
       OR (stage <> 'loss' AND NOT EXISTS (SELECT 1 FROM inventory_movements AS inbound JOIN inventory_movements AS outbound
            ON outbound.company_id = inbound.company_id AND outbound.id = inbound.counterpart_movement_id
            WHERE inbound.company_id = NEW.company_id AND inbound.journal_id = NEW.id AND outbound.journal_id = NEW.id
                AND inbound.source_kind = 'branch_transfer_' || stage AND outbound.source_kind = inbound.source_kind))
       OR (stage IN ('receipt', 'loss') AND NOT EXISTS (SELECT 1 FROM journals AS dispatch JOIN journal_versions AS revision
            ON revision.company_id = dispatch.company_id AND revision.journal_id = dispatch.id AND revision.version = dispatch.current_version
            WHERE dispatch.company_id = NEW.company_id AND dispatch.id = (op->>'dispatch_journal_id')::uuid
                AND dispatch.posted_at IS NOT NULL AND revision.digest = op->>'dispatch_digest'
                AND revision.operation->>'workflow' = 'inventory_branch_transfer'
                AND revision.operation->>'stage' = 'dispatch'
                AND revision.operation->>'transfer_id' = op->>'transfer_id'
                AND revision.operation->>'quantity' = op->>'dispatched_quantity'
                AND revision.operation->>'value_irr' = op->>'dispatch_value_irr'))
       OR (stage = 'loss' AND (coalesce(length(trim(op->>'reason')),0) = 0 OR NOT EXISTS (
           SELECT 1 FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
               AND version = NEW.current_version AND side = 'debit' AND account_id::text = op->>'expense_account_id'
               AND amount_irr = debit_total)))
    THEN
        RAISE EXCEPTION 'posted branch transfer must include both matching stock movements and their value' USING ERRCODE = 'check_violation';
    END IF;
    IF stage IN ('receipt','loss') THEN
        SELECT coalesce(sum((revision.operation->>'quantity')::numeric),0),
               coalesce(sum((revision.operation->>'value_irr')::numeric),0)
        INTO closed_quantity, closed_value FROM journals AS journal
        JOIN journal_versions AS revision ON revision.company_id = journal.company_id
            AND revision.journal_id = journal.id AND revision.version = journal.current_version
        WHERE journal.company_id = NEW.company_id AND journal.posted_at IS NOT NULL
            AND revision.operation->>'workflow' = 'inventory_branch_transfer'
            AND revision.operation->>'transfer_id' = op->>'transfer_id'
            AND revision.operation->>'stage' IN ('receipt','loss');
        IF closed_quantity > (op->>'dispatched_quantity')::numeric OR closed_value > (op->>'dispatch_value_irr')::numeric
            OR (stage = 'loss' AND (closed_quantity <> (op->>'dispatched_quantity')::numeric
                OR closed_value <> (op->>'dispatch_value_irr')::numeric)) THEN
            RAISE EXCEPTION 'branch receipt and loss must reconcile to dispatched stock' USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_branch_transfer_effects AFTER UPDATE ON journals
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
EXECUTE FUNCTION didban_require_branch_transfer_effects();
