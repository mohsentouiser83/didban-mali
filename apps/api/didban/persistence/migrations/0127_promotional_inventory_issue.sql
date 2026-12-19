-- A promotional issue has an approved, single FIFO movement and expense journal.
CREATE FUNCTION didban_guard_promotional_issue() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb;
BEGIN
    SELECT revision.operation INTO op FROM journals AS journal
    JOIN journal_versions AS revision ON revision.company_id = journal.company_id
        AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
        AND journal.posted_at IS NOT NULL AND revision.document_date = NEW.document_date
        AND revision.branch_id IS NOT DISTINCT FROM NEW.branch_id;
    IF op IS NULL OR op->>'workflow' IS DISTINCT FROM 'inventory_promotional_issue'
        OR NEW.source_document_id IS DISTINCT FROM (op->>'issue_id')::uuid
        OR NEW.source_line_id IS DISTINCT FROM NEW.source_document_id
        OR NEW.warehouse_id IS DISTINCT FROM (op->>'warehouse_id')::uuid
        OR NEW.item_id IS DISTINCT FROM (op->>'item_id')::uuid
        OR NEW.lot_id IS DISTINCT FROM (op->>'lot_id')::uuid
        OR NEW.quantity IS DISTINCT FROM (op->>'quantity')::numeric
        OR NEW.value_irr IS DISTINCT FROM (op->>'value_irr')::numeric
        OR NEW.direction <> 'out' OR NEW.movement_kind <> 'adjustment_out'
        OR NEW.ownership <> 'owned' OR NEW.stock_state <> 'available'
    THEN RAISE EXCEPTION 'promotional movement must match approved journal' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER inventory_promotional_issue_source_guard BEFORE INSERT ON inventory_movements
FOR EACH ROW WHEN (NEW.source_kind = 'promotional_issue') EXECUTE FUNCTION didban_guard_promotional_issue();

CREATE FUNCTION didban_require_promotional_issue() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb; moves integer; debit_total numeric; credit_total numeric;
BEGIN
    SELECT operation INTO op FROM journal_versions WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version;
    IF op->>'workflow' IS DISTINCT FROM 'inventory_promotional_issue' THEN RETURN NULL; END IF;
    SELECT count(*) INTO moves FROM inventory_movements WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND source_kind = 'promotional_issue';
    SELECT coalesce(sum(amount_irr) FILTER (WHERE side = 'debit'), 0),
        coalesce(sum(amount_irr) FILTER (WHERE side = 'credit'), 0)
        INTO debit_total, credit_total FROM journal_lines WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version AND NOT is_replacement;
    IF moves <> 1 OR debit_total <= 0 OR debit_total <> credit_total
        OR debit_total <> (op->>'value_irr')::numeric OR NOT EXISTS (
            SELECT 1 FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
            AND version = NEW.current_version AND side = 'debit'
            AND account_id::text = op->>'expense_account_id' AND amount_irr = debit_total)
    THEN RAISE EXCEPTION 'promotional journal requires matching stock and expense' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER journals_require_promotional_issue AFTER UPDATE ON journals
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
EXECUTE FUNCTION didban_require_promotional_issue();
