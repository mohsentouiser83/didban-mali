ALTER TABLE sales_invoice_receivables
    ADD COLUMN billing_timing varchar(16) NOT NULL DEFAULT 'after_delivery',
    ADD CONSTRAINT sales_invoice_billing_timing
        CHECK (billing_timing IN ('after_delivery', 'before_delivery'));

CREATE TABLE sales_invoice_delivery_obligations (
    company_id uuid NOT NULL,
    invoice_line_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    order_id uuid NOT NULL,
    order_line_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e26 AND scale(amount_irr) = 0),
    account_id uuid NOT NULL,
    PRIMARY KEY (company_id, invoice_line_id),
    FOREIGN KEY (company_id, invoice_id)
        REFERENCES sales_invoice_receivables (company_id, invoice_id),
    FOREIGN KEY (company_id, invoice_id, invoice_line_id)
        REFERENCES trade_document_lines (company_id, document_id, id),
    FOREIGN KEY (company_id, order_id, order_line_id)
        REFERENCES trade_order_lines (company_id, order_id, id),
    FOREIGN KEY (company_id, account_id) REFERENCES chart_accounts (company_id, id)
);

CREATE INDEX sales_invoice_delivery_obligations_order
    ON sales_invoice_delivery_obligations (company_id, order_id, order_line_id);
CREATE INDEX sales_invoice_delivery_obligations_invoice
    ON sales_invoice_delivery_obligations (company_id, invoice_id);

CREATE TABLE sales_invoice_delivery_allocations (
    company_id uuid NOT NULL,
    dispatch_line_id uuid NOT NULL,
    invoice_line_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    relieved_irr numeric NOT NULL CHECK (relieved_irr > 0 AND relieved_irr < 1e26 AND scale(relieved_irr) = 0),
    PRIMARY KEY (company_id, dispatch_line_id, invoice_line_id),
    FOREIGN KEY (company_id, dispatch_line_id)
        REFERENCES sales_dispatch_lines (company_id, dispatch_line_id),
    FOREIGN KEY (company_id, invoice_line_id)
        REFERENCES sales_invoice_delivery_obligations (company_id, invoice_line_id),
    FOREIGN KEY (company_id, invoice_line_id, dispatch_line_id)
        REFERENCES trade_document_matches (company_id, invoice_line_id, movement_line_id)
);

CREATE INDEX sales_invoice_delivery_allocations_invoice_line
    ON sales_invoice_delivery_allocations (company_id, invoice_line_id);

ALTER TABLE sales_invoice_delivery_obligations ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_invoice_delivery_obligations FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_invoice_delivery_obligations_company_isolation ON sales_invoice_delivery_obligations
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE sales_invoice_delivery_allocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_invoice_delivery_allocations FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_invoice_delivery_allocations_company_isolation ON sales_invoice_delivery_allocations
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_sales_delivery_available(
    target_company uuid, target_order uuid, target_order_line uuid
) RETURNS numeric
LANGUAGE sql STABLE AS $$
    SELECT ordered.quantity
        - coalesce((
            SELECT sum(delivered.quantity) FROM sales_dispatch_lines AS delivered
            WHERE delivered.company_id = ordered.company_id AND delivered.order_id = ordered.order_id
              AND delivered.order_line_id = ordered.id
        ), 0)
        - coalesce((
            SELECT sum(obligation.quantity) FROM sales_invoice_delivery_obligations AS obligation
            WHERE obligation.company_id = ordered.company_id AND obligation.order_id = ordered.order_id
              AND obligation.order_line_id = ordered.id
        ), 0)
        + coalesce((
            SELECT sum(allocation.quantity) FROM sales_invoice_delivery_allocations AS allocation
            JOIN sales_invoice_delivery_obligations AS obligation
              ON obligation.company_id = allocation.company_id AND obligation.invoice_line_id = allocation.invoice_line_id
            WHERE obligation.company_id = ordered.company_id AND obligation.order_id = ordered.order_id
              AND obligation.order_line_id = ordered.id
        ), 0)
    FROM trade_order_lines AS ordered
    WHERE ordered.company_id = target_company AND ordered.order_id = target_order AND ordered.id = target_order_line;
$$;

CREATE FUNCTION didban_sales_dispatch_allocated(target_company uuid, target_dispatch_line uuid)
RETURNS numeric
LANGUAGE sql STABLE AS $$
    SELECT coalesce((
        SELECT sum(quantity) FROM sales_invoice_allocations
        WHERE company_id = target_company AND dispatch_line_id = target_dispatch_line
    ), 0) + coalesce((
        SELECT sum(quantity) FROM sales_invoice_delivery_allocations
        WHERE company_id = target_company AND dispatch_line_id = target_dispatch_line
    ), 0);
$$;

CREATE FUNCTION didban_guard_sales_delivery_obligation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || NEW.order_id::text, 0
    ));
    IF NOT EXISTS (
        SELECT 1 FROM sales_invoice_receivables AS receivable
        JOIN trade_document_lines AS invoiced
          ON invoiced.company_id = receivable.company_id AND invoiced.document_id = receivable.invoice_id
        JOIN trade_order_lines AS ordered
          ON ordered.company_id = invoiced.company_id AND ordered.order_id = invoiced.order_id
          AND ordered.id = invoiced.order_line_id
        WHERE receivable.company_id = NEW.company_id AND receivable.invoice_id = NEW.invoice_id
          AND receivable.billing_timing = 'before_delivery' AND receivable.order_id = NEW.order_id
          AND invoiced.id = NEW.invoice_line_id AND ordered.id = NEW.order_line_id
          AND invoiced.quantity = NEW.quantity AND invoiced.unit_price_irr = ordered.unit_price_irr
          AND NEW.amount_irr = invoiced.unit_price_irr * NEW.quantity
          AND NOT EXISTS (
              SELECT 1 FROM trade_document_matches AS matched
              JOIN sales_dispatch_lines AS delivered
                ON delivered.company_id = matched.company_id AND delivered.dispatch_line_id = matched.movement_line_id
              WHERE matched.company_id = invoiced.company_id AND matched.invoice_line_id = invoiced.id
          )
    ) THEN
        RAISE EXCEPTION 'a delivery obligation requires an exactly priced invoice line before delivery'
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.quantity > didban_sales_delivery_available(NEW.company_id, NEW.order_id, NEW.order_line_id)
    THEN
        RAISE EXCEPTION 'delivery obligations exceed the remaining ordered quantity'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_invoice_delivery_obligations_source_guard
    BEFORE INSERT ON sales_invoice_delivery_obligations
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_delivery_obligation();

CREATE FUNCTION didban_guard_sales_invoice_after_delivery_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    matched_order uuid;
    delivered_quantity numeric;
BEGIN
    SELECT receivable.order_id, delivered.quantity INTO matched_order, delivered_quantity
    FROM sales_invoice_receivables AS receivable
    JOIN sales_dispatch_lines AS delivered ON delivered.company_id = receivable.company_id
    WHERE receivable.company_id = NEW.company_id AND receivable.invoice_id = NEW.invoice_id
      AND receivable.billing_timing = 'after_delivery'
      AND delivered.dispatch_line_id = NEW.dispatch_line_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'this invoice allocation requires billing after delivery'
            USING ERRCODE = 'check_violation';
    END IF;

    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || matched_order::text, 0
    ));
    IF NEW.quantity + didban_sales_dispatch_allocated(NEW.company_id, NEW.dispatch_line_id) > delivered_quantity
    THEN
        RAISE EXCEPTION 'sales invoice and obligation allocations exceed the delivered quantity'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_invoice_allocations_billing_guard
    BEFORE INSERT ON sales_invoice_allocations
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_invoice_after_delivery_allocation();

CREATE FUNCTION didban_guard_sales_delivery_allocation() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    matched_order uuid;
    dispatch_identity uuid;
    posted_journal uuid;
    posted_version integer;
    liability_account uuid;
    obligation_quantity numeric;
    delivered_quantity numeric;
    previous_quantity numeric;
    previous_relief numeric;
    ledger_relief numeric;
BEGIN
    SELECT obligation.order_id, dispatch.dispatch_id, journal.id, journal.current_version,
           obligation.account_id, obligation.quantity, delivered.quantity
    INTO matched_order, dispatch_identity, posted_journal, posted_version,
         liability_account, obligation_quantity, delivered_quantity
    FROM sales_invoice_delivery_obligations AS obligation
    JOIN sales_invoice_receivables AS receivable
      ON receivable.company_id = obligation.company_id AND receivable.invoice_id = obligation.invoice_id
    JOIN trade_documents AS invoice
      ON invoice.company_id = obligation.company_id AND invoice.id = obligation.invoice_id
    JOIN trade_document_matches AS matched
      ON matched.company_id = obligation.company_id AND matched.invoice_line_id = obligation.invoice_line_id
    JOIN sales_dispatch_lines AS delivered
      ON delivered.company_id = matched.company_id AND delivered.dispatch_line_id = matched.movement_line_id
    JOIN sales_dispatch_postings AS dispatch
      ON dispatch.company_id = delivered.company_id AND dispatch.dispatch_id = delivered.dispatch_id
    JOIN journals AS journal
      ON journal.company_id = dispatch.company_id AND journal.id = dispatch.journal_id
      AND journal.sales_dispatch_id = dispatch.dispatch_id
    WHERE obligation.company_id = NEW.company_id AND obligation.invoice_line_id = NEW.invoice_line_id
      AND delivered.dispatch_line_id = NEW.dispatch_line_id AND journal.posted_at IS NOT NULL
      AND receivable.billing_timing = 'before_delivery' AND dispatch.order_id = obligation.order_id
      AND delivered.order_line_id = obligation.order_line_id
      AND dispatch.warehouse_id = invoice.warehouse_id
      AND dispatch.branch_id IS NOT DISTINCT FROM invoice.branch_id
      AND invoice.document_date <= dispatch.document_date AND matched.quantity = NEW.quantity
      AND NEW.relieved_irr * obligation.quantity = obligation.amount_irr * NEW.quantity
      AND NEW.relieved_irr * delivered.quantity = delivered.revenue_irr * NEW.quantity;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'delivery relief requires a matching posted obligation and exact consideration'
            USING ERRCODE = 'check_violation';
    END IF;

    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || matched_order::text, 0
    ));
    SELECT coalesce(sum(quantity), 0) INTO previous_quantity
    FROM sales_invoice_delivery_allocations
    WHERE company_id = NEW.company_id AND invoice_line_id = NEW.invoice_line_id;
    IF previous_quantity + NEW.quantity > obligation_quantity
        OR NEW.quantity + didban_sales_dispatch_allocated(NEW.company_id, NEW.dispatch_line_id) > delivered_quantity
    THEN
        RAISE EXCEPTION 'delivery allocations exceed the remaining obligation or dispatched quantity'
            USING ERRCODE = 'check_violation';
    END IF;

    SELECT coalesce(sum(line.amount_irr), 0) INTO ledger_relief FROM journal_lines AS line
    WHERE line.company_id = NEW.company_id AND line.journal_id = posted_journal
      AND line.version = posted_version AND line.account_id = liability_account
      AND line.side = 'debit' AND NOT line.is_replacement;
    SELECT coalesce(sum(allocation.relieved_irr), 0) INTO previous_relief
    FROM sales_invoice_delivery_allocations AS allocation
    JOIN sales_dispatch_lines AS delivered
      ON delivered.company_id = allocation.company_id AND delivered.dispatch_line_id = allocation.dispatch_line_id
    JOIN sales_invoice_delivery_obligations AS obligation
      ON obligation.company_id = allocation.company_id AND obligation.invoice_line_id = allocation.invoice_line_id
    WHERE delivered.company_id = NEW.company_id AND delivered.dispatch_id = dispatch_identity
      AND obligation.account_id = liability_account;
    IF previous_relief + NEW.relieved_irr > ledger_relief THEN
        RAISE EXCEPTION 'delivery relief exceeds the dispatch journal debit to the obligation account'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_invoice_delivery_allocations_source_guard
    BEFORE INSERT ON sales_invoice_delivery_allocations
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_delivery_allocation();

CREATE OR REPLACE FUNCTION didban_require_sales_invoice_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    invoice_timing varchar(16);
    receivable_amount numeric;
    debit_amount numeric;
    credit_amount numeric;
BEGIN
    SELECT billing_timing, amount_irr INTO invoice_timing, receivable_amount
    FROM sales_invoice_receivables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id AND journal_id = NEW.id;
    SELECT sum(amount_irr) FILTER (WHERE side = 'debit'), sum(amount_irr) FILTER (WHERE side = 'credit')
    INTO debit_amount, credit_amount
    FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
        AND version = NEW.current_version AND NOT is_replacement;
    IF receivable_amount IS NULL
        OR receivable_amount IS DISTINCT FROM debit_amount
        OR receivable_amount IS DISTINCT FROM credit_amount
    THEN
        RAISE EXCEPTION 'a posted sales invoice requires its balanced customer receivable'
            USING ERRCODE = 'check_violation';
    END IF;

    IF invoice_timing = 'before_delivery' THEN
        IF receivable_amount IS DISTINCT FROM (
            SELECT sum(amount_irr) FROM sales_invoice_delivery_obligations
            WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id
        ) OR EXISTS (
            SELECT 1 FROM trade_document_lines AS invoiced
            LEFT JOIN sales_invoice_delivery_obligations AS obligation
              ON obligation.company_id = invoiced.company_id AND obligation.invoice_line_id = invoiced.id
            WHERE invoiced.company_id = NEW.company_id AND invoiced.document_id = NEW.sales_invoice_id
              AND obligation.quantity IS DISTINCT FROM invoiced.quantity
        ) OR EXISTS (
            SELECT 1 FROM sales_invoice_delivery_obligations AS obligation
            WHERE obligation.company_id = NEW.company_id AND obligation.invoice_id = NEW.sales_invoice_id
            GROUP BY obligation.account_id
            HAVING sum(obligation.amount_irr) IS DISTINCT FROM (
                SELECT sum(line.amount_irr) FROM journal_lines AS line
                WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
                  AND line.version = NEW.current_version AND line.account_id = obligation.account_id
                  AND line.side = 'credit' AND NOT line.is_replacement
            )
        ) THEN
            RAISE EXCEPTION 'an invoice before delivery requires its complete billed delivery obligations'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF receivable_amount IS DISTINCT FROM (
        SELECT sum(cleared_irr) FROM sales_invoice_allocations
        WHERE company_id = NEW.company_id AND invoice_id = NEW.sales_invoice_id
    ) OR EXISTS (
        SELECT 1 FROM trade_document_lines AS invoiced
        LEFT JOIN sales_invoice_allocations AS allocation
          ON allocation.company_id = invoiced.company_id AND allocation.invoice_line_id = invoiced.id
        WHERE invoiced.company_id = NEW.company_id AND invoiced.document_id = NEW.sales_invoice_id
        GROUP BY invoiced.id, invoiced.quantity
        HAVING sum(allocation.quantity) IS DISTINCT FROM invoiced.quantity
    ) THEN
        RAISE EXCEPTION 'an invoice after delivery requires its complete delivery allocations'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION didban_require_sales_dispatch_delivery_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    matched_order uuid;
BEGIN
    SELECT order_id INTO matched_order FROM sales_dispatch_postings
    WHERE company_id = NEW.company_id AND dispatch_id = NEW.sales_dispatch_id AND journal_id = NEW.id;
    IF matched_order IS NULL THEN
        -- The original dispatch constraint handles missing stock and FIFO evidence.
        RETURN NULL;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || matched_order::text, 0
    ));
    IF EXISTS (
        SELECT 1 FROM sales_dispatch_lines AS delivered
        WHERE delivered.company_id = NEW.company_id AND delivered.dispatch_id = NEW.sales_dispatch_id
          AND didban_sales_delivery_available(delivered.company_id, delivered.order_id, delivered.order_line_id) < 0
    ) OR EXISTS (
        SELECT 1 FROM sales_dispatch_lines AS delivered
        JOIN trade_document_matches AS matched
          ON matched.company_id = delivered.company_id AND matched.movement_line_id = delivered.dispatch_line_id
        JOIN sales_invoice_delivery_obligations AS obligation
          ON obligation.company_id = matched.company_id AND obligation.invoice_line_id = matched.invoice_line_id
        LEFT JOIN sales_invoice_delivery_allocations AS allocation
          ON allocation.company_id = obligation.company_id AND allocation.invoice_line_id = obligation.invoice_line_id
          AND allocation.dispatch_line_id = delivered.dispatch_line_id
        WHERE delivered.company_id = NEW.company_id AND delivered.dispatch_id = NEW.sales_dispatch_id
          AND allocation.quantity IS DISTINCT FROM matched.quantity
    ) OR EXISTS (
        SELECT 1 FROM sales_dispatch_lines AS delivered
        JOIN sales_invoice_delivery_allocations AS allocation
          ON allocation.company_id = delivered.company_id AND allocation.dispatch_line_id = delivered.dispatch_line_id
        JOIN sales_invoice_delivery_obligations AS obligation
          ON obligation.company_id = allocation.company_id AND obligation.invoice_line_id = allocation.invoice_line_id
        WHERE delivered.company_id = NEW.company_id AND delivered.dispatch_id = NEW.sales_dispatch_id
        GROUP BY obligation.account_id
        HAVING sum(allocation.relieved_irr) IS DISTINCT FROM (
            SELECT sum(line.amount_irr) FROM journal_lines AS line
            WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
              AND line.version = NEW.current_version AND line.account_id = obligation.account_id
              AND line.side = 'debit' AND NOT line.is_replacement
        )
    ) THEN
        RAISE EXCEPTION 'a posted sales dispatch requires its ordered capacity and matched delivery relief'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_sales_dispatch_delivery_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.sales_dispatch_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_sales_dispatch_delivery_effects();
