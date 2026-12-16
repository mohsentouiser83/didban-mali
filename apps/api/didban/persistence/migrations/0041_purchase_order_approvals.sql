CREATE TABLE purchase_order_approvals (
    company_id uuid NOT NULL REFERENCES companies (id),
    order_id uuid NOT NULL,
    order_version integer NOT NULL CHECK (order_version > 0),
    order_digest char(64) NOT NULL CHECK (order_digest ~ '^[0-9a-f]{64}$'),
    warehouse_id uuid NOT NULL,
    warehouse_kind varchar(20) GENERATED ALWAYS AS ('warehouse'::varchar) STORED,
    expected_receipt_date date NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, order_id),
    FOREIGN KEY (company_id, order_id) REFERENCES trade_orders (company_id, id),
    FOREIGN KEY (company_id, warehouse_id, warehouse_kind)
        REFERENCES master_data_records (company_id, id, kind)
);

CREATE INDEX purchase_order_approvals_supply
    ON purchase_order_approvals (company_id, warehouse_id, expected_receipt_date);

ALTER TABLE purchase_order_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_order_approvals FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_order_approvals_company ON purchase_order_approvals
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_purchase_order_approval() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_orders AS purchase
        JOIN master_data_records AS warehouse
          ON warehouse.company_id = purchase.company_id AND warehouse.id = NEW.warehouse_id
        WHERE purchase.company_id = NEW.company_id AND purchase.id = NEW.order_id
          AND purchase.kind = 'purchase' AND purchase.version = NEW.order_version
          AND purchase.order_date <= NEW.expected_receipt_date
          AND warehouse.kind = 'warehouse' AND warehouse.is_active
          AND (warehouse.branch_id IS NULL OR warehouse.branch_id = purchase.branch_id)
    ) THEN
        RAISE EXCEPTION 'approval must refer to the same purchase order version and its warehouse scope'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_order_approvals_guard BEFORE INSERT ON purchase_order_approvals
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_order_approval();
