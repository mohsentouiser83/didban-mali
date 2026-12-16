ALTER TABLE trade_documents ADD UNIQUE (company_id, id);

CREATE TABLE purchase_invoice_withdrawals (
    company_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    reason varchar(500) NOT NULL CHECK (length(btrim(reason)) > 0),
    withdrawn_by uuid NOT NULL REFERENCES users (id),
    withdrawn_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, invoice_id),
    FOREIGN KEY (company_id, invoice_id) REFERENCES trade_documents (company_id, id)
);
ALTER TABLE purchase_invoice_withdrawals ENABLE ROW LEVEL SECURITY;
ALTER TABLE purchase_invoice_withdrawals FORCE ROW LEVEL SECURITY;
CREATE POLICY purchase_invoice_withdrawals_company ON purchase_invoice_withdrawals
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_purchase_invoice_withdrawal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    source_order uuid;
BEGIN
    SELECT invoice.order_id INTO source_order FROM trade_documents AS invoice
    JOIN trade_orders AS orders ON orders.company_id = invoice.company_id AND orders.id = invoice.order_id
    WHERE invoice.company_id = NEW.company_id AND invoice.id = NEW.invoice_id
      AND invoice.document_type = 'invoice' AND orders.kind = 'purchase';
    IF source_order IS NULL THEN
        RAISE EXCEPTION 'withdrawal requires a purchase invoice' USING ERRCODE = 'check_violation';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    IF EXISTS (
        SELECT 1 FROM journals WHERE company_id = NEW.company_id
          AND purchase_invoice_id = NEW.invoice_id AND posted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'a posted purchase invoice requires a linked correction'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_invoice_withdrawals_guard BEFORE INSERT ON purchase_invoice_withdrawals
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_invoice_withdrawal();

CREATE FUNCTION didban_guard_withdrawn_purchase_invoice_posting() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    source_order uuid;
BEGIN
    SELECT order_id INTO source_order FROM trade_documents
    WHERE company_id = NEW.company_id AND id = NEW.purchase_invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    IF EXISTS (
        SELECT 1 FROM purchase_invoice_withdrawals
        WHERE company_id = NEW.company_id AND invoice_id = NEW.purchase_invoice_id
    ) THEN
        RAISE EXCEPTION 'the purchase invoice was withdrawn' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_guard_withdrawn_purchase_invoice BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.purchase_invoice_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_withdrawn_purchase_invoice_posting();
