ALTER TABLE settlements ADD COLUMN sales_order_id uuid;
ALTER TABLE settlements ADD FOREIGN KEY (company_id, sales_order_id)
    REFERENCES trade_orders (company_id, id);
ALTER TABLE settlements ADD CHECK (
    sales_order_id IS NULL OR (direction = 'receipt' AND currency_code IS NULL
        AND instrument_kind IN ('cash_box', 'bank_account') AND purchase_order_id IS NULL)
);

CREATE OR REPLACE FUNCTION didban_guard_order_payment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_orders AS orders
        WHERE orders.company_id = NEW.company_id
          AND orders.id = coalesce(NEW.purchase_order_id, NEW.sales_order_id)
          AND orders.kind = CASE WHEN NEW.direction = 'receipt' THEN 'sale' ELSE 'purchase' END
          AND orders.counterparty_id = NEW.counterparty_id
          AND orders.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND orders.order_date <= NEW.settlement_date
    ) THEN
        RAISE EXCEPTION 'the settlement must match its order, counterparty and branch'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER settlements_sales_order_guard BEFORE INSERT ON settlements
    FOR EACH ROW WHEN (NEW.sales_order_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_order_payment();

CREATE FUNCTION didban_guard_order_receipt_allocation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM settlements AS receipt
        JOIN sales_invoice_receivables AS receivable
          ON receivable.company_id = receipt.company_id AND receivable.invoice_id = NEW.sales_invoice_id
        WHERE receipt.company_id = NEW.company_id AND receipt.id = NEW.settlement_id
          AND receipt.sales_order_id IS NOT NULL AND receivable.order_id <> receipt.sales_order_id
    ) THEN
        RAISE EXCEPTION 'the invoice must belong to the order linked to its receipt'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER settlement_allocations_sales_order_guard BEFORE INSERT ON settlement_allocations
    FOR EACH ROW WHEN (NEW.sales_invoice_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_order_receipt_allocation();

ALTER TABLE supplier_advance_applications RENAME TO advance_applications;
ALTER TABLE advance_applications RENAME COLUMN invoice_id TO purchase_invoice_id;
ALTER TABLE advance_applications ALTER COLUMN purchase_invoice_id DROP NOT NULL;
ALTER TABLE advance_applications ADD COLUMN sales_invoice_id uuid;
ALTER TABLE advance_applications ADD CHECK ((purchase_invoice_id IS NULL) <> (sales_invoice_id IS NULL));
ALTER TABLE advance_applications ADD FOREIGN KEY (company_id, sales_invoice_id)
    REFERENCES sales_invoice_receivables (company_id, invoice_id);
CREATE INDEX advance_applications_sales_invoice
    ON advance_applications (company_id, sales_invoice_id) WHERE sales_invoice_id IS NOT NULL;

ALTER TABLE journals RENAME COLUMN supplier_advance_application_id TO advance_application_id;

CREATE VIEW posted_advance_applications WITH (security_invoker = true) AS
SELECT application.company_id, application.settlement_id, application.purchase_invoice_id,
       application.sales_invoice_id, application.document_date, application.amount_irr
FROM advance_applications AS application
JOIN journals AS entry
  ON entry.company_id = application.company_id AND entry.advance_application_id = application.id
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
SELECT company_id, settlement_id, sales_invoice_id, purchase_invoice_id, amount_irr, document_date, NULL::date
FROM posted_advance_applications;

DROP VIEW posted_supplier_advance_applications;
DROP TRIGGER journals_guard_supplier_advance_application ON journals;
DROP FUNCTION didban_guard_supplier_advance_application();

CREATE FUNCTION didban_guard_advance_application() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    application advance_applications%ROWTYPE;
    target uuid;
    source_advance numeric;
    invoice_value numeric;
    source_journal uuid;
    invoice_journal uuid;
    advance_role text;
    invoice_role text;
    advance_side text;
    invoice_side text;
BEGIN
    SELECT * INTO STRICT application FROM advance_applications
    WHERE company_id = NEW.company_id AND id = NEW.advance_application_id;
    target := coalesce(application.purchase_invoice_id, application.sales_invoice_id);
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement:' || NEW.company_id::text || ':' || application.settlement_id::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || target::text, 0
    ));

    SELECT posting.advance_irr, obligation.amount_irr, posting.journal_id, obligation.journal_id,
           CASE source.direction WHEN 'receipt' THEN 'customer_advance' ELSE 'supplier_advance' END,
           CASE source.direction WHEN 'receipt' THEN 'receivable' ELSE 'payable' END,
           CASE source.direction WHEN 'receipt' THEN 'credit' ELSE 'debit' END,
           CASE source.direction WHEN 'receipt' THEN 'debit' ELSE 'credit' END
    INTO source_advance, invoice_value, source_journal, invoice_journal,
         advance_role, invoice_role, advance_side, invoice_side
    FROM settlements AS source
    JOIN settlement_postings AS posting
      ON posting.company_id = source.company_id AND posting.settlement_id = source.id
    JOIN LATERAL (
        SELECT payable.amount_irr, payable.journal_id
        FROM purchase_invoice_payables AS payable
        WHERE payable.company_id = source.company_id AND payable.invoice_id = application.purchase_invoice_id
          AND source.purchase_order_id = payable.order_id AND source.counterparty_id = payable.supplier_id
          AND (payable.currency_code IS NULL OR payable.currency_code = 'IRR')
        UNION ALL
        SELECT receivable.amount_irr, receivable.journal_id
        FROM sales_invoice_receivables AS receivable
        WHERE receivable.company_id = source.company_id AND receivable.invoice_id = application.sales_invoice_id
          AND source.sales_order_id = receivable.order_id AND source.counterparty_id = receivable.customer_id
          AND (receivable.currency_code IS NULL OR receivable.currency_code = 'IRR')
    ) AS obligation ON true
    JOIN trade_documents AS invoice ON invoice.company_id = source.company_id AND invoice.id = target
    JOIN journal_versions AS review
      ON review.company_id = NEW.company_id AND review.journal_id = NEW.id
      AND review.version = NEW.current_version
    WHERE source.company_id = NEW.company_id AND source.id = application.settlement_id
      AND invoice.branch_id IS NOT DISTINCT FROM source.branch_id
      AND review.branch_id IS NOT DISTINCT FROM source.branch_id
      AND review.document_date = application.document_date
      AND application.document_date >= greatest(source.settlement_date, invoice.document_date);

    IF source_advance IS NULL OR EXISTS (
        SELECT 1 FROM journals
        WHERE company_id = NEW.company_id AND reverses_id = source_journal AND posted_at IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'application requires a posted advance and invoice of the same order'
            USING ERRCODE = 'check_violation';
    END IF;
    IF didban_has_later_settlement_effect(NEW.company_id, target, application.document_date)
       OR EXISTS (
           SELECT 1 FROM trade_returns WHERE company_id = NEW.company_id
             AND (source_purchase_invoice_id = target OR source_invoice_id = target)
             AND status = 'posted' AND document_date > application.document_date
       ) THEN
        RAISE EXCEPTION 'the invoice has a later settlement or return'
            USING ERRCODE = 'check_violation';
    END IF;
    IF application.amount_irr + coalesce((
        SELECT sum(amount_irr) FROM posted_advance_applications
        WHERE company_id = NEW.company_id AND settlement_id = application.settlement_id
    ), 0) > source_advance OR application.amount_irr + coalesce((
        SELECT sum(amount_irr) FROM settlement_allocation_timeline
        WHERE company_id = NEW.company_id AND (purchase_invoice_id = target OR sales_invoice_id = target)
          AND reversal_date IS NULL
    ), 0) + coalesce((
        SELECT sum(payable_reduction_irr) FROM purchase_return_postings
        WHERE company_id = NEW.company_id AND invoice_id = application.purchase_invoice_id
    ), 0) + coalesce((
        SELECT sum(receivable_reduction_irr) FROM sales_return_postings
        WHERE company_id = NEW.company_id AND invoice_id = application.sales_invoice_id
    ), 0) > invoice_value THEN
        RAISE EXCEPTION 'application exceeds the available advance or invoice balance'
            USING ERRCODE = 'check_violation';
    END IF;

    IF (SELECT count(*) FROM journal_lines WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version) <> 2
       OR EXISTS (
          SELECT 1 FROM (VALUES (source_journal, advance_role, advance_side),
                                (invoice_journal, invoice_role, invoice_side))
            AS expected(journal_id, account_role, side)
          WHERE NOT EXISTS (
            SELECT 1 FROM journals AS original
            JOIN journal_versions AS witness
              ON witness.company_id = original.company_id AND witness.journal_id = original.id
              AND witness.version = original.current_version
            JOIN journal_lines AS prior
              ON prior.company_id = witness.company_id AND prior.journal_id = witness.journal_id
              AND prior.version = witness.version
            JOIN journal_lines AS applied
              ON applied.company_id = original.company_id AND applied.journal_id = NEW.id
              AND applied.version = NEW.current_version AND applied.side <> expected.side
              AND applied.account_id = prior.account_id
            WHERE original.company_id = NEW.company_id AND original.id = expected.journal_id
              AND prior.side = expected.side AND NOT prior.is_replacement
              AND prior.account_id::text = witness.operation -> 'account_mappings'
                  -> expected.account_role ->> 'account_id'
              AND applied.amount_irr = application.amount_irr AND NOT applied.is_replacement
              AND (applied.detail1_id, applied.detail2_id, applied.project_id, applied.cost_center_id,
                   applied.sales_channel_id) IS NOT DISTINCT FROM
                  (prior.detail1_id, prior.detail2_id, prior.project_id, prior.cost_center_id,
                   prior.sales_channel_id)
          )
       ) THEN
        RAISE EXCEPTION 'an advance application must offset the original advance and invoice'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_guard_advance_application BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL
                       AND NEW.advance_application_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_advance_application();

CREATE OR REPLACE FUNCTION didban_guard_applied_supplier_advance_reversal() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source_id uuid;
    application_id uuid;
BEGIN
    SELECT settlement_id, advance_application_id INTO source_id, application_id
    FROM journals WHERE company_id = NEW.company_id AND id = NEW.reverses_id;
    IF application_id IS NOT NULL THEN
        RAISE EXCEPTION 'an advance application requires its own correction workflow'
            USING ERRCODE = 'check_violation';
    END IF;
    IF source_id IS NOT NULL THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.settlement:' || NEW.company_id::text || ':' || source_id::text, 0
        ));
        IF EXISTS (
            SELECT 1 FROM posted_advance_applications
            WHERE company_id = NEW.company_id AND settlement_id = source_id
        ) THEN
            RAISE EXCEPTION 'an applied advance cannot be reversed' USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
