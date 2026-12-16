ALTER TABLE purchase_requisitions ADD UNIQUE (company_id, id);

CREATE TABLE purchase_supplier_quotes (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    requisition_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    supplier_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    supplier_name varchar(200) NOT NULL,
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    quoted_on date NOT NULL,
    valid_until date NOT NULL CHECK (valid_until >= quoted_on),
    expected_delivery_date date CHECK (expected_delivery_date >= quoted_on),
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    unit_price_irr numeric NOT NULL CHECK (
        unit_price_irr >= 0 AND unit_price_irr < 1e18 AND scale(unit_price_irr) <= 6
    ),
    evidence varchar(500) NOT NULL CHECK (length(btrim(evidence)) > 0),
    request_key varchar(120) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest char(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, requisition_id, id),
    UNIQUE (company_id, requisition_id, request_key),
    UNIQUE (company_id, requisition_id, supplier_id, reference),
    FOREIGN KEY (company_id, requisition_id) REFERENCES purchase_requisitions (company_id, id),
    FOREIGN KEY (company_id, supplier_id, supplier_kind)
        REFERENCES master_data_records (company_id, id, kind)
);

ALTER TABLE purchase_supplier_quotes ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_supplier_quotes FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_supplier_quotes_company ON purchase_supplier_quotes
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE purchase_requisitions ADD COLUMN selected_quote_id uuid;
ALTER TABLE purchase_requisitions ADD COLUMN quote_comparison_digest char(64);
ALTER TABLE purchase_requisitions ADD COLUMN quote_selection_reason varchar(500);
ALTER TABLE purchase_requisitions ADD FOREIGN KEY (company_id, id, selected_quote_id)
    REFERENCES purchase_supplier_quotes (company_id, requisition_id, id);
ALTER TABLE purchase_requisitions ADD CHECK (
    (selected_quote_id IS NULL AND quote_comparison_digest IS NULL AND quote_selection_reason IS NULL)
    OR (selected_quote_id IS NOT NULL AND status = 'converted' AND quote_comparison_digest IS NOT NULL
        AND quote_comparison_digest ~ '^[0-9a-f]{64}$'
        AND quote_selection_reason IS NOT NULL AND length(btrim(quote_selection_reason)) > 0)
);

CREATE FUNCTION didban_guard_purchase_supplier_quote() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    request_status varchar(12);
    requested_quantity numeric;
BEGIN
    SELECT status, quantity INTO request_status, requested_quantity FROM purchase_requisitions
    WHERE company_id = NEW.company_id AND id = NEW.requisition_id FOR UPDATE;
    IF request_status IS DISTINCT FROM 'pending' OR NEW.quantity IS DISTINCT FROM requested_quantity THEN
        RAISE EXCEPTION 'a supplier quote must cover the quantity of a pending purchase requisition'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_supplier_quotes_pending_guard BEFORE INSERT ON purchase_supplier_quotes
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_supplier_quote();

CREATE FUNCTION didban_guard_purchase_quote_selection() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.selected_quote_id IS NULL THEN
        IF EXISTS (
            SELECT 1 FROM purchase_supplier_quotes
            WHERE company_id = NEW.company_id AND requisition_id = NEW.id
        ) THEN
            RAISE EXCEPTION 'a purchase requisition with quotes requires a selected quote'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF NOT EXISTS (
        SELECT 1 FROM purchase_supplier_quotes AS quote
        JOIN trade_orders AS purchase
          ON purchase.company_id = quote.company_id AND purchase.id = NEW.purchase_order_id
        JOIN trade_order_lines AS line
          ON line.company_id = purchase.company_id AND line.order_id = purchase.id
        JOIN master_data_records AS supplier
          ON supplier.company_id = quote.company_id AND supplier.id = quote.supplier_id
        WHERE quote.company_id = NEW.company_id AND quote.requisition_id = NEW.id
          AND quote.id = NEW.selected_quote_id AND quote.supplier_id = purchase.counterparty_id
          AND line.position = 1 AND line.unit_price_irr = quote.unit_price_irr
          AND line.quantity = quote.quantity
          AND NEW.order_date BETWEEN quote.quoted_on AND quote.valid_until
          AND (quote.expected_delivery_date IS NULL OR quote.expected_delivery_date >= NEW.order_date)
          AND supplier.is_active
        FOR SHARE OF supplier
    ) THEN
        RAISE EXCEPTION 'the purchase draft must match an eligible selected quote'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_requisitions_quote_selection_guard BEFORE UPDATE ON purchase_requisitions
    FOR EACH ROW WHEN (NEW.status = 'converted')
    EXECUTE FUNCTION didban_guard_purchase_quote_selection();
