ALTER TABLE settlements ADD COLUMN purchase_order_id uuid;
ALTER TABLE settlements ADD FOREIGN KEY (company_id, purchase_order_id)
    REFERENCES trade_orders (company_id, id);
ALTER TABLE settlements ADD CHECK (
    purchase_order_id IS NULL OR (
        direction = 'payment' AND currency_code IS NULL
        AND instrument_kind IN ('cash_box', 'bank_account')
    )
);

CREATE FUNCTION didban_guard_order_payment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_orders AS orders
        WHERE orders.company_id = NEW.company_id AND orders.id = NEW.purchase_order_id
          AND orders.kind = 'purchase' AND orders.counterparty_id = NEW.counterparty_id
          AND orders.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND orders.order_date <= NEW.settlement_date
    ) THEN
        RAISE EXCEPTION 'the payment must belong to its supplier purchase order'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER settlements_order_guard BEFORE INSERT ON settlements
    FOR EACH ROW WHEN (NEW.purchase_order_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_order_payment();

CREATE FUNCTION didban_guard_order_payment_allocation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM settlements AS payment
        JOIN purchase_invoice_payables AS payable
          ON payable.company_id = payment.company_id AND payable.invoice_id = NEW.purchase_invoice_id
        WHERE payment.company_id = NEW.company_id AND payment.id = NEW.settlement_id
          AND payment.purchase_order_id IS NOT NULL
          AND payable.order_id <> payment.purchase_order_id
    ) THEN
        RAISE EXCEPTION 'the invoice must belong to the order linked to its payment'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER settlement_allocations_order_guard BEFORE INSERT ON settlement_allocations
    FOR EACH ROW WHEN (NEW.purchase_invoice_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_order_payment_allocation();

CREATE TABLE supplier_advance_applications (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    settlement_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    document_date date NOT NULL,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest char(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, settlement_id, request_key),
    FOREIGN KEY (company_id, settlement_id) REFERENCES settlement_postings (company_id, settlement_id),
    FOREIGN KEY (company_id, invoice_id) REFERENCES purchase_invoice_payables (company_id, invoice_id)
);
CREATE INDEX supplier_advance_applications_invoice ON supplier_advance_applications (company_id, invoice_id);
ALTER TABLE supplier_advance_applications ENABLE ROW LEVEL SECURITY;
ALTER TABLE supplier_advance_applications FORCE ROW LEVEL SECURITY;
CREATE POLICY supplier_advance_applications_company ON supplier_advance_applications
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE journals ADD COLUMN supplier_advance_application_id uuid;
ALTER TABLE journals ADD UNIQUE (company_id, supplier_advance_application_id);
ALTER TABLE journals ADD FOREIGN KEY (company_id, supplier_advance_application_id)
    REFERENCES supplier_advance_applications (company_id, id);
ALTER TABLE journals ADD CHECK (supplier_advance_application_id IS NULL OR (
    kind = 'manual' AND request_key = 'system:supplier-advance:' || supplier_advance_application_id::text
));

CREATE VIEW posted_supplier_advance_applications WITH (security_invoker = true) AS
SELECT application.company_id, application.settlement_id, application.invoice_id,
       application.document_date, application.amount_irr
FROM supplier_advance_applications AS application
JOIN journals AS entry
  ON entry.company_id = application.company_id AND entry.supplier_advance_application_id = application.id
  AND entry.posted_at IS NOT NULL;

CREATE OR REPLACE VIEW settlement_allocation_timeline WITH (security_invoker = true) AS
SELECT allocation.company_id, allocation.settlement_id, allocation.sales_invoice_id,
       allocation.purchase_invoice_id, allocation.amount_irr, settled.settlement_date,
       revision.document_date AS reversal_date
FROM settlement_allocations AS allocation
JOIN settlements AS settled
  ON settled.company_id = allocation.company_id AND settled.id = allocation.settlement_id
JOIN settlement_postings AS posting
  ON posting.company_id = allocation.company_id AND posting.settlement_id = allocation.settlement_id
LEFT JOIN journals AS reversal
  ON reversal.company_id = posting.company_id AND reversal.reverses_id = posting.journal_id
  AND reversal.posted_at IS NOT NULL
LEFT JOIN journal_versions AS revision
  ON revision.company_id = reversal.company_id AND revision.journal_id = reversal.id
  AND revision.version = reversal.current_version
UNION ALL
SELECT company_id, settlement_id, NULL::uuid, invoice_id, amount_irr, document_date, NULL::date
FROM posted_supplier_advance_applications;

CREATE FUNCTION didban_guard_supplier_advance_application() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    application supplier_advance_applications%ROWTYPE;
    source_advance numeric;
    invoice_value numeric;
    source_journal uuid;
    invoice_journal uuid;
BEGIN
    SELECT * INTO STRICT application FROM supplier_advance_applications
    WHERE company_id = NEW.company_id AND id = NEW.supplier_advance_application_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement:' || NEW.company_id::text || ':' || application.settlement_id::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || application.invoice_id::text, 0
    ));
    SELECT posting.advance_irr, payable.amount_irr, posting.journal_id, payable.journal_id
    INTO source_advance, invoice_value, source_journal, invoice_journal
    FROM settlements AS payment
    JOIN settlement_postings AS posting
      ON posting.company_id = payment.company_id AND posting.settlement_id = payment.id
    JOIN purchase_invoice_payables AS payable
      ON payable.company_id = payment.company_id AND payable.invoice_id = application.invoice_id
    JOIN trade_documents AS invoice
      ON invoice.company_id = payable.company_id AND invoice.id = payable.invoice_id
    JOIN journal_versions AS review
      ON review.company_id = NEW.company_id AND review.journal_id = NEW.id
      AND review.version = NEW.current_version
    WHERE payment.company_id = NEW.company_id AND payment.id = application.settlement_id
      AND payment.purchase_order_id = payable.order_id AND payment.counterparty_id = payable.supplier_id
      AND (payable.currency_code IS NULL OR payable.currency_code = 'IRR')
      AND invoice.branch_id IS NOT DISTINCT FROM payment.branch_id
      AND review.branch_id IS NOT DISTINCT FROM payment.branch_id
      AND review.document_date = application.document_date
      AND application.document_date >= greatest(payment.settlement_date, invoice.document_date);

    IF source_advance IS NULL OR EXISTS (
        SELECT 1 FROM journals
        WHERE company_id = NEW.company_id AND reverses_id = source_journal AND posted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'application requires a posted supplier advance and invoice of the same order'
            USING ERRCODE = 'check_violation';
    END IF;
    IF didban_has_later_settlement_effect(NEW.company_id, application.invoice_id, application.document_date)
       OR EXISTS (
           SELECT 1 FROM trade_returns WHERE company_id = NEW.company_id
             AND source_purchase_invoice_id = application.invoice_id
             AND status = 'posted' AND document_date > application.document_date
       ) THEN
        RAISE EXCEPTION 'the invoice has a later settlement or return'
            USING ERRCODE = 'check_violation';
    END IF;
    IF application.amount_irr + coalesce((
        SELECT sum(amount_irr) FROM posted_supplier_advance_applications
        WHERE company_id = NEW.company_id AND settlement_id = application.settlement_id
    ), 0) > source_advance OR application.amount_irr + coalesce((
        SELECT sum(amount_irr) FROM settlement_allocation_timeline
        WHERE company_id = NEW.company_id AND purchase_invoice_id = application.invoice_id
          AND reversal_date IS NULL
    ), 0) + coalesce((
        SELECT sum(payable_reduction_irr) FROM purchase_return_postings
        WHERE company_id = NEW.company_id AND invoice_id = application.invoice_id
    ), 0) > invoice_value THEN
        RAISE EXCEPTION 'application exceeds the available advance or invoice balance'
            USING ERRCODE = 'check_violation';
    END IF;

    IF (SELECT count(*) FROM journal_lines WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version) <> 2
       OR NOT EXISTS (
          SELECT 1 FROM journal_lines AS applied
          JOIN journals AS original ON original.company_id = applied.company_id AND original.id = source_journal
          JOIN journal_versions AS witness
            ON witness.company_id = original.company_id AND witness.journal_id = original.id
            AND witness.version = original.current_version
          JOIN journal_lines AS prior
            ON prior.company_id = witness.company_id AND prior.journal_id = witness.journal_id
            AND prior.version = witness.version
          WHERE applied.company_id = NEW.company_id AND applied.journal_id = NEW.id
            AND applied.version = NEW.current_version AND applied.side = 'credit'
            AND applied.amount_irr = application.amount_irr AND NOT applied.is_replacement
            AND prior.side = 'debit' AND NOT prior.is_replacement
            AND prior.account_id::text = witness.operation #>> '{account_mappings,supplier_advance,account_id}'
            AND applied.account_id = prior.account_id
            AND (applied.detail1_id, applied.detail2_id, applied.project_id, applied.cost_center_id,
                 applied.sales_channel_id) IS NOT DISTINCT FROM
                (prior.detail1_id, prior.detail2_id, prior.project_id, prior.cost_center_id, prior.sales_channel_id)
       ) OR NOT EXISTS (
          SELECT 1 FROM journal_lines AS applied
          JOIN journals AS original ON original.company_id = applied.company_id AND original.id = invoice_journal
          JOIN journal_versions AS witness
            ON witness.company_id = original.company_id AND witness.journal_id = original.id
            AND witness.version = original.current_version
          JOIN journal_lines AS prior
            ON prior.company_id = witness.company_id AND prior.journal_id = witness.journal_id
            AND prior.version = witness.version
          WHERE applied.company_id = NEW.company_id AND applied.journal_id = NEW.id
            AND applied.version = NEW.current_version AND applied.side = 'debit'
            AND applied.amount_irr = application.amount_irr AND NOT applied.is_replacement
            AND prior.side = 'credit' AND NOT prior.is_replacement
            AND prior.account_id::text = witness.operation #>> '{account_mappings,payable,account_id}'
            AND applied.account_id = prior.account_id
            AND (applied.detail1_id, applied.detail2_id, applied.project_id, applied.cost_center_id,
                 applied.sales_channel_id) IS NOT DISTINCT FROM
                (prior.detail1_id, prior.detail2_id, prior.project_id, prior.cost_center_id, prior.sales_channel_id)
       ) THEN
        RAISE EXCEPTION 'an advance application must offset the original advance and payable'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_guard_supplier_advance_application BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL
                       AND NEW.supplier_advance_application_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_supplier_advance_application();

CREATE FUNCTION didban_guard_applied_supplier_advance_reversal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    payment_id uuid;
    application_id uuid;
BEGIN
    SELECT settlement_id, supplier_advance_application_id INTO payment_id, application_id
    FROM journals WHERE company_id = NEW.company_id AND id = NEW.reverses_id;
    IF application_id IS NOT NULL THEN
        RAISE EXCEPTION 'an advance application requires its own correction workflow'
            USING ERRCODE = 'check_violation';
    END IF;
    IF payment_id IS NOT NULL THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.settlement:' || NEW.company_id::text || ':' || payment_id::text, 0
        ));
        IF EXISTS (
            SELECT 1 FROM posted_supplier_advance_applications
            WHERE company_id = NEW.company_id AND settlement_id = payment_id
        ) THEN
            RAISE EXCEPTION 'an applied supplier advance cannot be reversed'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_guard_applied_advance_reversal BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.reverses_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_applied_supplier_advance_reversal();
