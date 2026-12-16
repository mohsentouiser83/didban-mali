CREATE TABLE customer_payment_promises (
    company_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    request_key varchar(120) NOT NULL,
    request_digest char(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    promised_on date,
    currency_code char(3) NOT NULL CHECK (currency_code ~ '^[A-Z]{3}$'),
    promised_amount numeric(48, 10),
    open_at_capture_amount numeric(48, 10)
        CHECK (open_at_capture_amount IS NULL OR open_at_capture_amount >= 0),
    evidence varchar(500) NOT NULL CHECK (length(btrim(evidence)) > 0),
    recorded_by uuid NOT NULL REFERENCES users (id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, invoice_id, version),
    UNIQUE (company_id, invoice_id, request_key),
    FOREIGN KEY (company_id, invoice_id)
        REFERENCES sales_invoice_receivables (company_id, invoice_id),
    CHECK (
        (promised_on IS NULL AND promised_amount IS NULL) OR
        (promised_on IS NOT NULL AND promised_amount IS NOT NULL
            AND open_at_capture_amount IS NOT NULL
            AND promised_amount > 0 AND promised_amount <= open_at_capture_amount)
    ),
    CHECK (currency_code <> 'IRR' OR promised_amount = trunc(promised_amount))
);

ALTER TABLE customer_payment_promises ENABLE ROW LEVEL SECURITY;
ALTER TABLE customer_payment_promises FORCE ROW LEVEL SECURITY;
CREATE POLICY customer_payment_promise_company_scope ON customer_payment_promises
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
