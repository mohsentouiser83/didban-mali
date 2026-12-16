-- D38: landed-cost documents and cost allocation evidence.

ALTER TABLE inventory_item_profiles
    ADD COLUMN weight_per_base_unit numeric
        CHECK (weight_per_base_unit > 0 AND weight_per_base_unit < 1e18);

ALTER TABLE journals ADD COLUMN purchase_cost_id uuid;

CREATE TABLE purchase_cost_documents (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    cost_date date NOT NULL,
    branch_id uuid,
    counterparty_id uuid,
    counterparty_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    basis varchar(8) NOT NULL CHECK (basis IN ('value', 'quantity', 'weight')),
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    request_key varchar(120) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest varchar(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, request_key),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, counterparty_id, counterparty_kind)
        REFERENCES master_data_records (company_id, id, kind)
);

ALTER TABLE journals ADD CONSTRAINT journals_purchase_cost_source
    FOREIGN KEY (company_id, purchase_cost_id) REFERENCES purchase_cost_documents (company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_purchase_cost UNIQUE (company_id, purchase_cost_id);
ALTER TABLE journals ADD CONSTRAINT journals_purchase_cost_identity
    UNIQUE (company_id, purchase_cost_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_purchase_cost_request_identity CHECK (
    purchase_cost_id IS NULL OR (
        kind = 'manual' AND source_id IS NULL AND purchase_receipt_id IS NULL
        AND purchase_invoice_id IS NULL AND sales_dispatch_id IS NULL
        AND sales_invoice_id IS NULL AND settlement_id IS NULL
        AND request_key = 'system:purchase-cost:' || purchase_cost_id::text
    )
);

CREATE TABLE purchase_cost_lines (
    company_id uuid NOT NULL,
    cost_id uuid NOT NULL,
    position integer NOT NULL CHECK (position BETWEEN 1 AND 100),
    receipt_line_id uuid NOT NULL,
    layer_id uuid NOT NULL,
    basis_amount numeric NOT NULL CHECK (basis_amount > 0 AND basis_amount < 1e24),
    allocated_irr numeric NOT NULL CHECK (allocated_irr > 0 AND allocated_irr < 1e24 AND scale(allocated_irr) = 0),
    remaining_share_irr numeric NOT NULL CHECK (remaining_share_irr >= 0 AND remaining_share_irr < 1e24 AND scale(remaining_share_irr) = 0),
    consumed_share_irr numeric NOT NULL CHECK (consumed_share_irr >= 0 AND consumed_share_irr < 1e24 AND scale(consumed_share_irr) = 0),
    PRIMARY KEY (company_id, cost_id, position),
    UNIQUE (company_id, cost_id, receipt_line_id),
    FOREIGN KEY (company_id, cost_id) REFERENCES purchase_cost_documents (company_id, id),
    FOREIGN KEY (company_id, layer_id) REFERENCES inventory_cost_layers (company_id, id),
    CHECK (remaining_share_irr + consumed_share_irr = allocated_irr)
);

CREATE INDEX purchase_cost_lines_layer ON purchase_cost_lines (company_id, layer_id);
CREATE INDEX purchase_cost_documents_date ON purchase_cost_documents (company_id, cost_date, created_at);

ALTER TABLE purchase_cost_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_cost_documents FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_cost_documents_company_isolation ON purchase_cost_documents
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE purchase_cost_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_cost_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_cost_lines_company_isolation ON purchase_cost_lines
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_purchase_cost_line() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM purchase_cost_documents AS cost
        JOIN inventory_cost_layers AS layer
          ON layer.company_id = cost.company_id AND layer.id = NEW.layer_id
        JOIN inventory_movements AS movement
          ON movement.company_id = layer.company_id AND movement.id = layer.movement_id
        WHERE cost.company_id = NEW.company_id AND cost.id = NEW.cost_id
          AND movement.movement_kind = 'purchase_receipt'
          AND movement.source_line_id = NEW.receipt_line_id
          AND movement.document_date <= cost.cost_date
    ) THEN
        RAISE EXCEPTION 'a purchase cost line requires an eligible receipt layer'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_cost_lines_source_guard BEFORE INSERT ON purchase_cost_lines
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_cost_line();

CREATE FUNCTION didban_require_purchase_cost_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    total numeric;
    allocated numeric;
BEGIN
    IF NEW.purchase_cost_id IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT amount_irr INTO total FROM purchase_cost_documents
    WHERE company_id = NEW.company_id AND id = NEW.purchase_cost_id;
    SELECT coalesce(sum(allocated_irr), 0) INTO allocated FROM purchase_cost_lines
    WHERE company_id = NEW.company_id AND cost_id = NEW.purchase_cost_id;
    IF total IS NULL OR total IS DISTINCT FROM allocated THEN
        RAISE EXCEPTION 'a posted purchase cost requires exact allocation lines'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_purchase_cost_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.purchase_cost_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_purchase_cost_effects();
