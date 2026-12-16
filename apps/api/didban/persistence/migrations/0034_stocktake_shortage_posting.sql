-- A shortage uses the same confirmed journal, count evidence and FIFO ledger transaction.
ALTER TABLE inventory_stocktake_lines
    ADD COLUMN id uuid NOT NULL DEFAULT gen_random_uuid(),
    ADD CONSTRAINT inventory_stocktake_line_identity UNIQUE (company_id, id);

ALTER TABLE journals
    ADD COLUMN stocktake_id uuid,
    ADD CONSTRAINT journals_stocktake_source
        FOREIGN KEY (company_id, stocktake_id) REFERENCES inventory_stocktakes (company_id, id),
    ADD CONSTRAINT journals_one_per_stocktake UNIQUE (company_id, stocktake_id),
    ADD CONSTRAINT journals_stocktake_request_identity CHECK (
        stocktake_id IS NULL OR (
            kind = 'manual' AND source_id IS NULL AND purchase_receipt_id IS NULL
            AND purchase_invoice_id IS NULL AND purchase_cost_id IS NULL
            AND sales_dispatch_id IS NULL AND sales_invoice_id IS NULL AND settlement_id IS NULL
            AND treasury_dispatch_id IS NULL AND treasury_receipt_id IS NULL
            AND template_origin_id IS NULL AND reverses_id IS NULL AND replaces_id IS NULL
            AND request_key = 'system:stocktake-shortage:' || stocktake_id::text
        )
    );

ALTER TABLE inventory_stocktakes DROP CONSTRAINT stocktake_verified_status;
ALTER TABLE inventory_stocktakes ADD CONSTRAINT stocktake_verified_status CHECK (
    NOT ledger_based
    OR (status = 'draft' AND posted_by IS NULL AND posted_at IS NULL)
    OR (status IN ('confirmed', 'adjusted') AND posted_by IS NOT NULL AND posted_at IS NOT NULL)
);

CREATE OR REPLACE FUNCTION didban_confirm_stocktake_count() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NOT NEW.ledger_based OR NEW.status <> 'draft' OR NEW.version <> 1 THEN
            RAISE EXCEPTION 'new stocktakes must start as ledger-based drafts'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status <> 'draft' OR NEW.version <> OLD.version + 1 OR NOT OLD.ledger_based
        OR NOT EXISTS (
            SELECT 1 FROM inventory_stocktake_lines
            WHERE company_id = NEW.company_id AND stocktake_id = NEW.id
        )
    THEN
        RAISE EXCEPTION 'only a ledger-based stocktake draft can be approved'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status = 'adjusted' AND EXISTS (
        SELECT 1 FROM journals
        WHERE company_id = NEW.company_id AND stocktake_id = NEW.id
          AND posted_by = NEW.posted_by AND posted_at = NEW.posted_at
    ) THEN
        RETURN NEW;
    END IF;
    IF NEW.status <> 'confirmed' OR EXISTS (
        SELECT 1 FROM inventory_stocktake_lines
        WHERE company_id = NEW.company_id AND stocktake_id = NEW.id
          AND counted_quantity <> expected_quantity
    ) THEN
        RAISE EXCEPTION 'only an unchanged ledger-based count without variances can be confirmed'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION didban_stocktake_shortage_source() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM inventory_stocktakes AS count
        JOIN inventory_stocktake_lines AS line
          ON line.company_id = count.company_id AND line.stocktake_id = count.id
        JOIN journals AS journal
          ON journal.company_id = count.company_id AND journal.stocktake_id = count.id
        JOIN journal_versions AS revision
          ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
          AND revision.version = journal.current_version
        CROSS JOIN LATERAL jsonb_array_elements(revision.operation -> 'shortages') AS evidence
        WHERE count.company_id = NEW.company_id AND count.id = NEW.source_document_id
          AND count.ledger_based AND count.status = 'draft'
          AND count.version::text = revision.operation ->> 'count_version'
          AND line.id = NEW.source_line_id
          AND evidence ->> 'line_id' = line.id::text
          AND NEW.value_irr = (evidence ->> 'value_irr')::numeric
          AND journal.id = NEW.journal_id AND journal.posted_at IS NOT NULL
          AND NEW.document_date = count.count_date AND NEW.document_date = revision.document_date
          AND NEW.branch_id IS NOT DISTINCT FROM count.branch_id
          AND NEW.branch_id IS NOT DISTINCT FROM revision.branch_id
          AND NEW.warehouse_id = count.warehouse_id AND NEW.item_id = line.item_id
          AND NEW.lot_id IS NOT DISTINCT FROM line.lot_id AND NEW.stock_state = line.stock_state
          AND NEW.ownership = 'owned' AND NEW.movement_kind = 'adjustment_out'
          AND NEW.direction = 'out' AND NEW.quantity = line.expected_quantity - line.counted_quantity
    ) THEN
        RAISE EXCEPTION 'a shortage movement requires its exact approved count and journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_stocktake_shortage_source_guard
    BEFORE INSERT ON inventory_movements FOR EACH ROW
    WHEN (NEW.source_kind = 'stocktake_shortage')
    EXECUTE FUNCTION didban_stocktake_shortage_source();

CREATE FUNCTION didban_require_stocktake_shortage_effects() RETURNS trigger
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
        SELECT 1
        FROM inventory_stocktake_lines AS line
        LEFT JOIN inventory_movements AS move
          ON move.company_id = line.company_id AND move.source_line_id = line.id
          AND move.source_kind = 'stocktake_shortage' AND move.journal_id = NEW.id
        WHERE line.company_id = NEW.company_id AND line.stocktake_id = NEW.stocktake_id
          AND (line.counted_quantity > line.expected_quantity
               OR (line.counted_quantity < line.expected_quantity AND move.id IS NULL))
    ) THEN
        RAISE EXCEPTION 'a posted stocktake requires every shortage movement and no surplus'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(value_irr), 0) INTO adjusted_value
    FROM inventory_movements
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND source_kind = 'stocktake_shortage';
    SELECT coalesce(sum(amount_irr), 0) INTO debit_value
    FROM journal_lines
    WHERE company_id = NEW.company_id AND journal_id = NEW.id
      AND version = NEW.current_version AND side = 'debit' AND NOT is_replacement;
    IF adjusted_value <= 0 OR adjusted_value <> debit_value THEN
        RAISE EXCEPTION 'stocktake valuation must equal the posted journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_stocktake_shortage_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.stocktake_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_stocktake_shortage_effects();
