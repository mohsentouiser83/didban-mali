ALTER TABLE commercial_credit_limits ADD UNIQUE (company_id, id);

CREATE TABLE sales_order_confirmations (
    company_id uuid NOT NULL,
    order_id uuid NOT NULL,
    order_version integer NOT NULL CHECK (order_version > 0),
    order_digest varchar(64) NOT NULL CHECK (order_digest ~ '^[0-9a-f]{64}$'),
    limit_id uuid,
    basis jsonb NOT NULL CHECK (jsonb_typeof(basis) = 'object'),
    exception_reason varchar(500),
    approved_by uuid NOT NULL REFERENCES users(id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, order_id),
    FOREIGN KEY (company_id, order_id) REFERENCES trade_orders (company_id, id),
    FOREIGN KEY (company_id, limit_id) REFERENCES commercial_credit_limits (company_id, id),
    CHECK (exception_reason IS NULL OR length(btrim(exception_reason)) > 0)
);

ALTER TABLE sales_order_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE sales_order_confirmations FORCE ROW LEVEL SECURITY;
CREATE POLICY sales_order_confirmations_company_scope ON sales_order_confirmations
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
