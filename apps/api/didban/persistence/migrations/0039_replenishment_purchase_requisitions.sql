ALTER TABLE inventory_replenishment_policies
    ADD UNIQUE (company_id, id);

CREATE TABLE purchase_requisitions (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    policy_id uuid NOT NULL,
    policy_version integer NOT NULL CHECK (policy_version > 0),
    order_date date NOT NULL,
    basis varchar(16) NOT NULL CHECK (basis IN ('current_stock', 'after_transfers')),
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    preview_digest char(64) NOT NULL CHECK (preview_digest ~ '^[0-9a-f]{64}$'),
    evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence) = 'object'),
    request_key varchar(120) NOT NULL CHECK (length(btrim(request_key)) > 0),
    status varchar(12) NOT NULL,
    version integer NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    reviewed_by uuid REFERENCES users (id),
    reviewed_at timestamptz,
    resolution_digest char(64) CHECK (resolution_digest ~ '^[0-9a-f]{64}$'),
    dismissal_reason varchar(500),
    purchase_order_id uuid,
    UNIQUE (company_id, request_key),
    UNIQUE (company_id, purchase_order_id),
    FOREIGN KEY (company_id, policy_id) REFERENCES inventory_replenishment_policies (company_id, id),
    FOREIGN KEY (company_id, purchase_order_id) REFERENCES trade_orders (company_id, id),
    CHECK (
        (status = 'pending' AND version = 1 AND reviewed_by IS NULL AND reviewed_at IS NULL
         AND resolution_digest IS NULL AND dismissal_reason IS NULL AND purchase_order_id IS NULL)
        OR (status IN ('converted', 'dismissed') AND version = 2 AND reviewed_by IS NOT NULL
            AND reviewed_at IS NOT NULL AND resolution_digest IS NOT NULL
            AND ((status = 'converted' AND purchase_order_id IS NOT NULL AND dismissal_reason IS NULL)
                 OR (status = 'dismissed' AND purchase_order_id IS NULL
                     AND dismissal_reason IS NOT NULL AND length(btrim(dismissal_reason)) > 0)))
    )
);

CREATE UNIQUE INDEX purchase_requisitions_pending_policy
    ON purchase_requisitions (company_id, policy_id) WHERE status = 'pending';
CREATE UNIQUE INDEX purchase_requisitions_active_preview
    ON purchase_requisitions (company_id, policy_id, preview_digest)
    WHERE status IN ('pending', 'converted');
CREATE INDEX purchase_requisitions_listing ON purchase_requisitions (company_id, created_at DESC, id);

ALTER TABLE purchase_requisitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_requisitions FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_requisitions_company ON purchase_requisitions
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_purchase_requisition_review() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'a purchase requisition starts pending' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    IF OLD.status <> 'pending' OR NEW.status NOT IN ('converted', 'dismissed') THEN
        RAISE EXCEPTION 'a purchase requisition can only be reviewed once'
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.status = 'converted' AND NOT EXISTS (
        SELECT 1 FROM trade_orders AS purchase
        JOIN inventory_replenishment_policies AS policy
          ON policy.company_id = purchase.company_id AND policy.id = NEW.policy_id
        JOIN trade_order_lines AS line
          ON line.company_id = purchase.company_id AND line.order_id = purchase.id
        WHERE purchase.company_id = NEW.company_id AND purchase.id = NEW.purchase_order_id
          AND purchase.kind = 'purchase' AND purchase.status = 'draft'
          AND purchase.order_date = NEW.order_date AND purchase.created_by = NEW.reviewed_by
          AND purchase.branch_id IS NOT DISTINCT FROM policy.branch_id
          AND line.position = 1 AND line.item_id = policy.item_id AND line.quantity = NEW.quantity
          AND NOT EXISTS (
              SELECT 1 FROM trade_order_lines AS other
              WHERE other.company_id = purchase.company_id AND other.order_id = purchase.id
                AND other.position <> 1
          )
    ) THEN
        RAISE EXCEPTION 'purchase draft must match the reviewed requisition'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_requisitions_review_guard BEFORE INSERT OR UPDATE ON purchase_requisitions
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_requisition_review();
