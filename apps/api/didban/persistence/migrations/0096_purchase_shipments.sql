CREATE TABLE purchase_shipments (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    order_id uuid NOT NULL,
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    carrier varchar(200) NOT NULL CHECK (length(btrim(carrier)) > 0),
    transport_reference varchar(120) NOT NULL CHECK (length(btrim(transport_reference)) > 0),
    opened_on date NOT NULL,
    evidence varchar(500) NOT NULL CHECK (length(btrim(evidence)) > 0),
    version integer NOT NULL CHECK (version >= 1),
    request_key varchar(120) NOT NULL,
    request_digest varchar(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, order_id, id),
    UNIQUE (company_id, order_id, reference),
    UNIQUE (company_id, order_id, request_key),
    FOREIGN KEY (company_id, order_id)
        REFERENCES purchase_order_approvals (company_id, order_id)
);

CREATE TABLE purchase_shipment_events (
    company_id uuid NOT NULL,
    order_id uuid NOT NULL,
    shipment_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 1),
    kind varchar(20) NOT NULL CHECK (kind IN (
        'dispatched', 'arrived', 'customs_filed', 'customs_cleared', 'receipt_linked', 'cancelled'
    )),
    occurred_on date NOT NULL,
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    evidence varchar(500) NOT NULL CHECK (length(btrim(evidence)) > 0),
    receipt_id uuid,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, order_id, shipment_id, version),
    UNIQUE (company_id, receipt_id),
    CHECK ((kind = 'receipt_linked') = (receipt_id IS NOT NULL)),
    FOREIGN KEY (company_id, order_id, shipment_id)
        REFERENCES purchase_shipments (company_id, order_id, id),
    FOREIGN KEY (company_id, receipt_id, order_id)
        REFERENCES trade_documents (company_id, id, order_id)
);

CREATE UNIQUE INDEX purchase_shipment_milestone
    ON purchase_shipment_events (company_id, order_id, shipment_id, kind)
    WHERE kind <> 'receipt_linked';

ALTER TABLE purchase_shipments ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_shipments FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_shipments_company_scope ON purchase_shipments
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE purchase_shipment_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_shipment_events FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_shipment_events_company_scope ON purchase_shipment_events
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
