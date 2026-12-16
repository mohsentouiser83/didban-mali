CREATE TABLE sales_quotes (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    branch_id uuid,
    customer_id uuid NOT NULL,
    customer_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    quoted_on date NOT NULL,
    valid_until date NOT NULL CHECK (valid_until >= quoted_on),
    lines jsonb NOT NULL CHECK (jsonb_typeof(lines) = 'array' AND jsonb_array_length(lines) BETWEEN 1 AND 100),
    request_key varchar(120) NOT NULL,
    digest char(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, request_key),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, customer_id, customer_kind) REFERENCES master_data_records (company_id, id, kind)
);

CREATE TABLE sales_quote_conversions (
    company_id uuid NOT NULL,
    quote_id uuid NOT NULL,
    order_id uuid NOT NULL,
    quote_digest char(64) NOT NULL,
    order_date date NOT NULL,
    acceptance_evidence varchar(500) NOT NULL CHECK (length(btrim(acceptance_evidence)) > 0),
    approved_by uuid NOT NULL REFERENCES users (id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, quote_id),
    UNIQUE (company_id, order_id),
    FOREIGN KEY (company_id, quote_id) REFERENCES sales_quotes (company_id, id),
    FOREIGN KEY (company_id, order_id) REFERENCES trade_orders (company_id, id)
);

ALTER TABLE sales_quotes ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_quotes FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_quotes_company ON sales_quotes
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE sales_quote_conversions ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_quote_conversions FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_quote_conversions_company ON sales_quote_conversions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_sales_quote_conversion() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM sales_quotes AS quote
        JOIN trade_orders AS orders ON orders.company_id = quote.company_id AND orders.id = NEW.order_id
        WHERE quote.company_id = NEW.company_id AND quote.id = NEW.quote_id AND quote.digest = NEW.quote_digest
          AND NEW.order_date BETWEEN quote.quoted_on AND quote.valid_until
          AND orders.kind = 'sale' AND orders.branch_id IS NOT DISTINCT FROM quote.branch_id
          AND orders.counterparty_id = quote.customer_id AND orders.order_date = NEW.order_date
          AND orders.created_by = NEW.approved_by
          AND (SELECT count(*) FROM trade_order_lines
               WHERE company_id = orders.company_id AND order_id = orders.id) = jsonb_array_length(quote.lines)
          AND NOT EXISTS (
              SELECT 1 FROM jsonb_array_elements(quote.lines) WITH ORDINALITY AS offered(value, position)
              WHERE NOT EXISTS (
                  SELECT 1 FROM trade_order_lines AS ordered
                  WHERE ordered.company_id = orders.company_id AND ordered.order_id = orders.id
                    AND ordered.position = offered.position AND ordered.item_id::text = offered.value ->> 'item_id'
                    AND ordered.quantity = (offered.value ->> 'quantity')::numeric
                    AND ordered.unit_price_irr = (offered.value ->> 'unit_price_irr')::numeric
                    AND ordered.price_rule_id::text IS NOT DISTINCT FROM (offered.value ->> 'price_rule_id')
              )
          )
    ) THEN
        RAISE EXCEPTION 'a sales order must match the accepted quote' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sales_quote_conversions_guard BEFORE INSERT ON sales_quote_conversions
    FOR EACH ROW EXECUTE FUNCTION didban_guard_sales_quote_conversion();
