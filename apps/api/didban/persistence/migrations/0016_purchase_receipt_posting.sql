ALTER TABLE journal_versions ADD COLUMN operation jsonb
    CHECK (operation IS NULL OR jsonb_typeof(operation) = 'object');

ALTER TABLE trade_document_lines ADD CONSTRAINT trade_document_lines_receipt_identity
    UNIQUE (company_id, document_id, id, order_id, document_type, warehouse_id, order_line_id);
ALTER TABLE trade_documents ADD CONSTRAINT trade_documents_company_identity UNIQUE (company_id, id);
ALTER TABLE journals ADD COLUMN purchase_receipt_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_receipt_source
    FOREIGN KEY (company_id, purchase_receipt_id) REFERENCES trade_documents (company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_receipt UNIQUE (company_id, purchase_receipt_id);
ALTER TABLE journals ADD CONSTRAINT journals_receipt_identity UNIQUE (company_id, purchase_receipt_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_receipt_request_identity CHECK (
    purchase_receipt_id IS NULL OR (
        kind = 'manual' AND source_id IS NULL
        AND request_key = 'system:purchase-receipt:' || purchase_receipt_id::text
    )
);

CREATE TABLE purchase_receipt_layers (
    company_id uuid NOT NULL,
    receipt_line_id uuid NOT NULL,
    receipt_id uuid NOT NULL,
    order_id uuid NOT NULL,
    order_line_id uuid NOT NULL,
    item_id uuid NOT NULL,
    warehouse_id uuid NOT NULL,
    branch_id uuid,
    document_date date NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    value_irr numeric NOT NULL CHECK (value_irr > 0 AND value_irr < 1e24 AND scale(value_irr) = 0),
    journal_id uuid NOT NULL,
    movement_type varchar(10) GENERATED ALWAYS AS ('movement'::varchar) STORED,
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, receipt_line_id),
    FOREIGN KEY (company_id, receipt_id, order_id, movement_type, warehouse_id)
        REFERENCES trade_documents (company_id, id, order_id, document_type, warehouse_id),
    FOREIGN KEY (company_id, receipt_id, receipt_line_id, order_id,
                 movement_type, warehouse_id, order_line_id)
        REFERENCES trade_document_lines
            (company_id, document_id, id, order_id, document_type, warehouse_id, order_line_id),
    FOREIGN KEY (company_id, receipt_id, journal_id)
        REFERENCES journals (company_id, purchase_receipt_id, id),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id)
);

CREATE INDEX purchase_receipt_layers_order_capacity
    ON purchase_receipt_layers (company_id, order_id, order_line_id);
CREATE INDEX purchase_receipt_layers_journal
    ON purchase_receipt_layers (company_id, journal_id);
CREATE INDEX purchase_receipt_layers_fifo
    ON purchase_receipt_layers (company_id, warehouse_id, item_id, document_date, receipt_line_id);

ALTER TABLE purchase_receipt_layers ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_receipt_layers FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_receipt_layers_company_isolation ON purchase_receipt_layers
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_purchase_receipt_layer() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_documents AS receipt
        JOIN trade_order_lines AS ordered
          ON ordered.company_id = receipt.company_id AND ordered.order_id = receipt.order_id
        JOIN journals AS journal
          ON journal.company_id = receipt.company_id AND journal.purchase_receipt_id = receipt.id
        WHERE receipt.company_id = NEW.company_id AND receipt.id = NEW.receipt_id
          AND receipt.document_date = NEW.document_date
          AND receipt.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND ordered.id = NEW.order_line_id AND ordered.item_id = NEW.item_id
          AND journal.id = NEW.journal_id AND journal.posted_at IS NOT NULL
          AND journal.request_key = 'system:purchase-receipt:' || receipt.id::text
    ) THEN
        RAISE EXCEPTION 'a receipt layer requires its approved source journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_receipt_layers_source_guard BEFORE INSERT ON purchase_receipt_layers
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_receipt_layer();

-- Receipt journal posting and its stock layers must reach the same commit.
CREATE FUNCTION didban_require_purchase_receipt_layers() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.purchase_receipt_id IS NOT NULL AND (
        NOT EXISTS (
            SELECT 1 FROM purchase_receipt_layers
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
        )
        OR EXISTS (
            SELECT 1 FROM trade_document_lines AS line
            LEFT JOIN purchase_receipt_layers AS layer
                ON layer.company_id = line.company_id AND layer.receipt_line_id = line.id
            WHERE line.company_id = NEW.company_id AND line.document_id = NEW.purchase_receipt_id
              AND (layer.journal_id IS DISTINCT FROM NEW.id OR layer.quantity IS DISTINCT FROM line.quantity)
        )
        OR (
            SELECT sum(value_irr) FROM purchase_receipt_layers
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
        ) IS DISTINCT FROM (
            SELECT sum(amount_irr) FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version AND side = 'debit' AND NOT is_replacement
        )
    ) THEN
        RAISE EXCEPTION 'a posted receipt journal requires its valued receipt layers'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_purchase_receipt_layers
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
    EXECUTE FUNCTION didban_require_purchase_receipt_layers();
