-- The source guard follows the consumed FIFO layer to its posted accounting evidence.
ALTER TABLE sales_dispatch_allocations
    DROP CONSTRAINT sales_dispatch_allocations_company_id_receipt_line_id_fkey;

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
      );

    IF (issued_quantity, issued_value) IS DISTINCT FROM (NEW.quantity, NEW.cost_irr) THEN
        RAISE EXCEPTION 'a sales issue requires an eligible receipt layer with matching FIFO evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
