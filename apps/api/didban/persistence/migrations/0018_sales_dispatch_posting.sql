ALTER TABLE trade_order_lines ADD CONSTRAINT trade_order_lines_item_identity
    UNIQUE (company_id, order_id, id, item_id);
ALTER TABLE journals ADD COLUMN sales_dispatch_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_sales_dispatch_source
    FOREIGN KEY (company_id, sales_dispatch_id) REFERENCES trade_documents (company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_sales_dispatch UNIQUE (company_id, sales_dispatch_id);
ALTER TABLE journals ADD CONSTRAINT journals_sales_dispatch_identity UNIQUE (company_id, sales_dispatch_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_sales_dispatch_request_identity CHECK (
    sales_dispatch_id IS NULL OR (
        kind = 'manual' AND source_id IS NULL AND purchase_receipt_id IS NULL AND purchase_invoice_id IS NULL
        AND request_key = 'system:sales-dispatch:' || sales_dispatch_id::text
    )
);

CREATE TABLE sales_dispatch_postings (
    company_id uuid NOT NULL,
    dispatch_id uuid NOT NULL,
    order_id uuid NOT NULL,
    customer_id uuid NOT NULL,
    warehouse_id uuid NOT NULL,
    branch_id uuid,
    document_date date NOT NULL,
    journal_id uuid NOT NULL,
    revenue_irr numeric NOT NULL CHECK (revenue_irr > 0 AND revenue_irr < 1e26 AND scale(revenue_irr) = 0),
    cost_irr numeric NOT NULL CHECK (cost_irr > 0 AND cost_irr < 1e26 AND scale(cost_irr) = 0),
    movement_type varchar(10) GENERATED ALWAYS AS ('movement'::varchar) STORED,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, dispatch_id),
    UNIQUE (company_id, dispatch_id, order_id),
    FOREIGN KEY (company_id, dispatch_id, order_id, movement_type, warehouse_id)
        REFERENCES trade_documents (company_id, id, order_id, document_type, warehouse_id),
    FOREIGN KEY (company_id, order_id, customer_id)
        REFERENCES trade_orders (company_id, id, counterparty_id),
    FOREIGN KEY (company_id, dispatch_id, journal_id)
        REFERENCES journals (company_id, sales_dispatch_id, id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id)
);

CREATE INDEX sales_dispatch_postings_stock_date
    ON sales_dispatch_postings (company_id, warehouse_id, document_date);

CREATE TABLE sales_dispatch_lines (
    company_id uuid NOT NULL,
    dispatch_line_id uuid NOT NULL,
    dispatch_id uuid NOT NULL,
    order_id uuid NOT NULL,
    order_line_id uuid NOT NULL,
    item_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    revenue_irr numeric NOT NULL CHECK (revenue_irr > 0 AND revenue_irr < 1e26 AND scale(revenue_irr) = 0),
    cost_irr numeric NOT NULL CHECK (cost_irr > 0 AND cost_irr < 1e26 AND scale(cost_irr) = 0),
    PRIMARY KEY (company_id, dispatch_line_id),
    FOREIGN KEY (company_id, dispatch_id, order_id)
        REFERENCES sales_dispatch_postings (company_id, dispatch_id, order_id),
    FOREIGN KEY (company_id, dispatch_id, dispatch_line_id)
        REFERENCES trade_document_lines (company_id, document_id, id),
    FOREIGN KEY (company_id, order_id, order_line_id, item_id)
        REFERENCES trade_order_lines (company_id, order_id, id, item_id)
);

CREATE INDEX sales_dispatch_lines_order_capacity
    ON sales_dispatch_lines (company_id, order_id, order_line_id);
CREATE INDEX sales_dispatch_lines_posting
    ON sales_dispatch_lines (company_id, dispatch_id, item_id);

CREATE TABLE sales_dispatch_allocations (
    company_id uuid NOT NULL,
    dispatch_line_id uuid NOT NULL,
    receipt_line_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    cost_irr numeric NOT NULL CHECK (cost_irr > 0 AND cost_irr < 1e24 AND scale(cost_irr) = 0),
    PRIMARY KEY (company_id, dispatch_line_id, receipt_line_id),
    FOREIGN KEY (company_id, dispatch_line_id) REFERENCES sales_dispatch_lines (company_id, dispatch_line_id),
    FOREIGN KEY (company_id, receipt_line_id) REFERENCES purchase_receipt_layers (company_id, receipt_line_id)
);

CREATE INDEX sales_dispatch_allocations_receipts
    ON sales_dispatch_allocations (company_id, receipt_line_id);

ALTER TABLE sales_dispatch_postings ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_dispatch_postings FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_dispatch_postings_company_isolation ON sales_dispatch_postings
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE sales_dispatch_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_dispatch_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_dispatch_lines_company_isolation ON sales_dispatch_lines
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE sales_dispatch_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_dispatch_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_dispatch_allocations_company_isolation ON sales_dispatch_allocations
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_sales_dispatch_posting() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_documents AS dispatch
        JOIN trade_orders AS ordered
          ON ordered.company_id = dispatch.company_id AND ordered.id = dispatch.order_id
        JOIN journals AS journal
          ON journal.company_id = dispatch.company_id AND journal.sales_dispatch_id = dispatch.id
        WHERE dispatch.company_id = NEW.company_id AND dispatch.id = NEW.dispatch_id
          AND dispatch.document_date = NEW.document_date
          AND dispatch.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND ordered.kind = 'sale' AND journal.id = NEW.journal_id AND journal.posted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'a sales delivery requires its posted journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_dispatch_postings_source_guard BEFORE INSERT ON sales_dispatch_postings
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_dispatch_posting();

CREATE FUNCTION didban_guard_sales_dispatch_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM sales_dispatch_lines AS line
        JOIN sales_dispatch_postings AS dispatch
          ON dispatch.company_id = line.company_id AND dispatch.dispatch_id = line.dispatch_id
        JOIN purchase_receipt_layers AS layer
          ON layer.company_id = line.company_id AND layer.receipt_line_id = NEW.receipt_line_id
        WHERE line.company_id = NEW.company_id AND line.dispatch_line_id = NEW.dispatch_line_id
          AND layer.item_id = line.item_id AND layer.warehouse_id = dispatch.warehouse_id
          AND layer.branch_id IS NOT DISTINCT FROM dispatch.branch_id
          AND layer.document_date <= dispatch.document_date
    ) THEN
        RAISE EXCEPTION 'a sales issue requires an eligible receipt layer'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_dispatch_allocations_source_guard BEFORE INSERT ON sales_dispatch_allocations
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_dispatch_allocation();

CREATE FUNCTION didban_require_sales_dispatch_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    revenue numeric;
    cost numeric;
    line_revenue numeric;
    line_cost numeric;
BEGIN
    SELECT revenue_irr, cost_irr INTO revenue, cost FROM sales_dispatch_postings
    WHERE company_id = NEW.company_id AND dispatch_id = NEW.sales_dispatch_id AND journal_id = NEW.id;
    SELECT sum(revenue_irr), sum(cost_irr) INTO line_revenue, line_cost FROM sales_dispatch_lines
    WHERE company_id = NEW.company_id AND dispatch_id = NEW.sales_dispatch_id;

    IF revenue IS NULL OR (revenue, cost) IS DISTINCT FROM (line_revenue, line_cost)
    OR revenue + cost IS DISTINCT FROM (
        SELECT sum(amount_irr) FROM journal_lines
        WHERE company_id = NEW.company_id AND journal_id = NEW.id
          AND version = NEW.current_version AND side = 'debit' AND NOT is_replacement
    ) OR EXISTS (
        SELECT 1 FROM trade_document_lines AS source
        LEFT JOIN sales_dispatch_lines AS line
          ON line.company_id = source.company_id AND line.dispatch_line_id = source.id
        LEFT JOIN sales_dispatch_allocations AS allocation
          ON allocation.company_id = line.company_id AND allocation.dispatch_line_id = line.dispatch_line_id
        WHERE source.company_id = NEW.company_id AND source.document_id = NEW.sales_dispatch_id
        GROUP BY source.id, source.quantity, source.order_line_id, line.quantity, line.order_line_id, line.cost_irr
        HAVING (line.order_line_id, line.quantity) IS DISTINCT FROM (source.order_line_id, source.quantity)
            OR (sum(allocation.quantity), sum(allocation.cost_irr)) IS DISTINCT FROM (line.quantity, line.cost_irr)
    ) THEN
        RAISE EXCEPTION 'a posted sales delivery requires its revenue and FIFO allocations'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_sales_dispatch_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.sales_dispatch_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_sales_dispatch_effects();
