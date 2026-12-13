CREATE TABLE trade_orders (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    kind varchar(8) NOT NULL CHECK (kind IN ('purchase', 'sale')),
    order_date date NOT NULL,
    branch_id uuid,
    counterparty_id uuid NOT NULL,
    counterparty_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    counterparty_name varchar(200) NOT NULL CHECK (length(btrim(counterparty_name)) > 0),
    version integer NOT NULL CHECK (version = 1),
    status varchar(10) NOT NULL CHECK (status = 'draft'),
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest varchar(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, kind, request_key),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, counterparty_id, counterparty_kind)
        REFERENCES master_data_records (company_id, id, kind)
);

CREATE INDEX trade_orders_listing
    ON trade_orders (company_id, kind, order_date DESC, created_at DESC, id DESC);

CREATE TABLE trade_order_lines (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    order_id uuid NOT NULL,
    position integer NOT NULL CHECK (position BETWEEN 1 AND 100),
    item_id uuid NOT NULL,
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    item_name varchar(200) NOT NULL CHECK (length(btrim(item_name)) > 0),
    unit varchar(40) NOT NULL CHECK (length(btrim(unit)) > 0),
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    unit_price_irr numeric NOT NULL CHECK (
        unit_price_irr >= 0 AND unit_price_irr < 1e18 AND scale(unit_price_irr) <= 6
    ),
    UNIQUE (company_id, id),
    UNIQUE (company_id, order_id, position),
    FOREIGN KEY (company_id, order_id) REFERENCES trade_orders (company_id, id),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind)
);

ALTER TABLE trade_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE trade_orders FORCE ROW LEVEL SECURITY;
CREATE POLICY trade_orders_company_isolation ON trade_orders
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE trade_order_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE trade_order_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY trade_order_lines_company_isolation ON trade_order_lines
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
