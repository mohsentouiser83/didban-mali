-- A documented surplus uses the same immutable count and exact approved journal as a shortage.
CREATE FUNCTION didban_stocktake_surplus_source() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM inventory_stocktakes AS count
        JOIN inventory_stocktake_lines AS line
          ON line.company_id = count.company_id AND line.stocktake_id = count.id
        JOIN journals AS journal
          ON journal.company_id = count.company_id AND journal.stocktake_id = count.id
        JOIN journal_versions AS revision
          ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
          AND revision.version = journal.current_version
        CROSS JOIN LATERAL jsonb_array_elements(revision.operation -> 'surpluses') AS evidence
        JOIN journal_lines AS entry ON entry.company_id = journal.company_id
          AND entry.journal_id = journal.id AND entry.version = journal.current_version
          AND entry.position = (evidence ->> 'inventory_entry_position')::integer
        WHERE count.company_id = NEW.company_id AND count.id = NEW.source_document_id
          AND count.ledger_based AND count.status = 'draft'
          AND count.version::text = revision.operation ->> 'count_version'
          AND revision.operation ->> 'surplus_policy' = 'documented-cost-v1'
          AND line.id = NEW.source_line_id AND evidence ->> 'line_id' = line.id::text
          AND length(trim(evidence ->> 'evidence')) > 0
          AND NEW.value_irr > 0 AND NEW.value_irr = (evidence ->> 'value_irr')::numeric
          AND entry.side = 'debit' AND entry.amount_irr = NEW.value_irr
          AND entry.account_id::text = evidence ->> 'inventory_account_id'
          AND journal.id = NEW.journal_id AND journal.posted_at IS NOT NULL
          AND NEW.document_date = count.count_date AND NEW.document_date = revision.document_date
          AND NEW.branch_id IS NOT DISTINCT FROM count.branch_id
          AND NEW.branch_id IS NOT DISTINCT FROM revision.branch_id
          AND NEW.warehouse_id = count.warehouse_id AND NEW.item_id = line.item_id
          AND NEW.lot_id IS NOT DISTINCT FROM line.lot_id AND NEW.stock_state = line.stock_state
          AND NEW.ownership = 'owned' AND NEW.movement_kind = 'adjustment_in'
          AND NEW.direction = 'in' AND NEW.quantity = line.counted_quantity - line.expected_quantity
    ) THEN
        RAISE EXCEPTION 'a surplus movement requires its exact approved count and journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_stocktake_surplus_source_guard
    BEFORE INSERT ON inventory_movements FOR EACH ROW
    WHEN (NEW.source_kind = 'stocktake_surplus')
    EXECUTE FUNCTION didban_stocktake_surplus_source();

CREATE OR REPLACE FUNCTION didban_require_stocktake_shortage_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    adjusted_value numeric;
    debit_value numeric;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM inventory_stocktakes
        WHERE company_id = NEW.company_id AND id = NEW.stocktake_id AND status = 'adjusted'
          AND posted_by = NEW.posted_by AND posted_at = NEW.posted_at
    ) OR EXISTS (
        SELECT 1 FROM inventory_stocktake_lines AS line
        LEFT JOIN inventory_movements AS move
          ON move.company_id = line.company_id AND move.source_line_id = line.id
          AND move.journal_id = NEW.id
          AND move.source_kind = CASE WHEN line.counted_quantity > line.expected_quantity
            THEN 'stocktake_surplus' ELSE 'stocktake_shortage' END
        WHERE line.company_id = NEW.company_id AND line.stocktake_id = NEW.stocktake_id
          AND line.counted_quantity <> line.expected_quantity AND move.id IS NULL
    ) THEN
        RAISE EXCEPTION 'a posted stocktake requires every shortage movement and surplus movement'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(value_irr), 0) INTO adjusted_value
    FROM inventory_movements
    WHERE company_id = NEW.company_id AND journal_id = NEW.id
      AND source_kind IN ('stocktake_shortage', 'stocktake_surplus');
    SELECT coalesce(sum(amount_irr), 0) INTO debit_value
    FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
      AND version = NEW.current_version AND side = 'debit' AND NOT is_replacement;
    IF adjusted_value <= 0 OR adjusted_value <> debit_value THEN
        RAISE EXCEPTION 'stocktake valuation must equal the posted journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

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
    LEFT JOIN purchase_receipt_layers AS registered
      ON registered.company_id = receipt.company_id AND registered.receipt_line_id = receipt.source_line_id
      AND registered.journal_id = receipt.journal_id
    LEFT JOIN journals AS opening
      ON opening.company_id = receipt.company_id AND opening.id = receipt.journal_id
      AND opening.posted_at IS NOT NULL AND opening.reverses_id IS NULL
    LEFT JOIN journal_versions AS revision
      ON revision.company_id = opening.company_id AND revision.journal_id = opening.id
      AND revision.version = opening.current_version
    WHERE line.company_id = NEW.company_id AND line.dispatch_line_id = NEW.dispatch_line_id
      AND receipt.source_line_id = NEW.receipt_line_id
      AND receipt.item_id = line.item_id AND receipt.document_date <= dispatch.document_date
      AND (
          (receipt.movement_kind = 'purchase_receipt' AND registered.item_id = line.item_id
              AND registered.document_date <= dispatch.document_date)
          OR (receipt.movement_kind = 'opening' AND receipt.source_kind = 'opening_inventory'
              AND revision.is_opening AND revision.operation->>'workflow' = 'opening_inventory')
          OR (receipt.movement_kind = 'adjustment_in' AND receipt.source_kind = 'stocktake_surplus'
              AND opening.stocktake_id = receipt.source_document_id
              AND revision.operation->>'surplus_policy' = 'documented-cost-v1'
              AND EXISTS (SELECT 1 FROM jsonb_array_elements(revision.operation->'surpluses') AS evidence
                  WHERE evidence->>'line_id' = receipt.source_line_id::text
                  AND (evidence->>'value_irr')::numeric = receipt.value_irr))
      );

    IF (issued_quantity, issued_value) IS DISTINCT FROM (NEW.quantity, NEW.cost_irr) THEN
        RAISE EXCEPTION 'a sales issue requires an eligible receipt layer with matching FIFO evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
