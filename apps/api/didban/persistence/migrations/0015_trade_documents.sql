ALTER TABLE trade_order_lines ADD CONSTRAINT trade_order_lines_order_identity
    UNIQUE (company_id, order_id, id);

CREATE TABLE trade_documents (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    order_id uuid NOT NULL,
    document_type varchar(10) NOT NULL CHECK (document_type IN ('movement', 'invoice')),
    document_date date NOT NULL,
    warehouse_id uuid NOT NULL,
    warehouse_kind varchar(20) GENERATED ALWAYS AS ('warehouse'::varchar) STORED,
    warehouse_name varchar(200) NOT NULL CHECK (length(btrim(warehouse_name)) > 0),
    branch_id uuid,
    version integer NOT NULL CHECK (version = 1),
    status varchar(10) NOT NULL CHECK (status = 'draft'),
    request_key varchar(120) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest varchar(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id, order_id, document_type, warehouse_id),
    UNIQUE (company_id, order_id, document_type, request_key),
    FOREIGN KEY (company_id, order_id) REFERENCES trade_orders (company_id, id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, warehouse_id, warehouse_kind)
        REFERENCES master_data_records (company_id, id, kind)
);

CREATE INDEX trade_documents_order_listing
    ON trade_documents (company_id, order_id, document_type, document_date DESC, created_at DESC, id DESC);

CREATE TABLE trade_document_lines (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    document_id uuid NOT NULL,
    order_id uuid NOT NULL,
    document_type varchar(10) NOT NULL,
    warehouse_id uuid NOT NULL,
    order_line_id uuid NOT NULL,
    position integer NOT NULL CHECK (position BETWEEN 1 AND 100),
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    unit_price_irr numeric CHECK (
        unit_price_irr >= 0 AND unit_price_irr < 1e18 AND scale(unit_price_irr) <= 6
    ),
    CHECK ((unit_price_irr IS NOT NULL) = (document_type = 'invoice')),
    UNIQUE (company_id, document_id, position),
    UNIQUE (company_id, id, order_id, document_type, warehouse_id, order_line_id),
    FOREIGN KEY (company_id, document_id, order_id, document_type, warehouse_id)
        REFERENCES trade_documents (company_id, id, order_id, document_type, warehouse_id),
    FOREIGN KEY (company_id, order_id, order_line_id)
        REFERENCES trade_order_lines (company_id, order_id, id)
);

CREATE TABLE trade_document_matches (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    order_id uuid NOT NULL,
    warehouse_id uuid NOT NULL,
    order_line_id uuid NOT NULL,
    invoice_line_id uuid NOT NULL,
    invoice_type varchar(10) GENERATED ALWAYS AS ('invoice'::varchar) STORED,
    movement_line_id uuid NOT NULL,
    movement_type varchar(10) GENERATED ALWAYS AS ('movement'::varchar) STORED,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, invoice_line_id, movement_line_id),
    FOREIGN KEY (company_id, invoice_line_id, order_id, invoice_type, warehouse_id, order_line_id)
        REFERENCES trade_document_lines (company_id, id, order_id, document_type, warehouse_id, order_line_id),
    FOREIGN KEY (company_id, movement_line_id, order_id, movement_type, warehouse_id, order_line_id)
        REFERENCES trade_document_lines (company_id, id, order_id, document_type, warehouse_id, order_line_id)
);

CREATE INDEX trade_document_matches_movement
    ON trade_document_matches (company_id, movement_line_id);

ALTER TABLE trade_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE trade_documents FORCE ROW LEVEL SECURITY;
CREATE POLICY trade_documents_company_isolation ON trade_documents
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE trade_document_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE trade_document_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY trade_document_lines_company_isolation ON trade_document_lines
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE trade_document_matches ENABLE ROW LEVEL SECURITY;
ALTER TABLE trade_document_matches FORCE ROW LEVEL SECURITY;
CREATE POLICY trade_document_matches_company_isolation ON trade_document_matches
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
