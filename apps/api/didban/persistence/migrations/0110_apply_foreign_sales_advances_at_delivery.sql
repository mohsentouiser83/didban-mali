ALTER TABLE advance_applications
    ADD COLUMN invoice_reduction_irr numeric,
    ADD COLUMN delivery_journal_id uuid,
    ADD FOREIGN KEY (company_id, delivery_journal_id) REFERENCES journals (company_id, id),
    ADD CONSTRAINT advance_application_sale_rate_difference CHECK (
        num_nonnulls(invoice_reduction_irr, delivery_journal_id) = 0
        OR (num_nonnulls(invoice_reduction_irr, delivery_journal_id) = 2
            AND sales_invoice_id IS NOT NULL AND original_amount IS NOT NULL
            AND invoice_reduction_irr > 0 AND scale(invoice_reduction_irr) = 0
            AND invoice_reduction_irr <> amount_irr)
    );

CREATE OR REPLACE VIEW posted_advance_applications WITH (security_invoker = true) AS
SELECT application.company_id, application.settlement_id, application.purchase_invoice_id,
       application.sales_invoice_id, application.document_date, application.amount_irr,
       application.original_amount, application.invoice_reduction_irr
FROM advance_applications AS application
JOIN journals AS entry
  ON entry.company_id = application.company_id AND entry.advance_application_id = application.id
  AND entry.posted_at IS NOT NULL;

CREATE OR REPLACE VIEW settlement_allocation_timeline WITH (security_invoker = true) AS
SELECT allocation.company_id, allocation.settlement_id,
       coalesce(allocation.sales_invoice_id,
           CASE WHEN settled.direction = 'receipt' THEN allocation.opening_invoice_id END
       ) AS sales_invoice_id,
       coalesce(allocation.purchase_invoice_id,
           CASE WHEN settled.direction = 'payment' THEN allocation.opening_invoice_id END
       ) AS purchase_invoice_id, allocation.amount_irr, settled.settlement_date,
       revision.document_date AS reversal_date, allocation.original_amount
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
SELECT posted.company_id, posted.settlement_id, posted.sales_invoice_id, posted.purchase_invoice_id,
       coalesce(posted.invoice_reduction_irr, posted.amount_irr) AS amount_irr, posted.document_date,
       NULL::date, posted.original_amount
FROM posted_advance_applications AS posted;

CREATE OR REPLACE FUNCTION didban_guard_advance_application() RETURNS trigger LANGUAGE plpgsql AS $$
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
    applied_to_invoice numeric;
    revenue_change numeric;
BEGIN
    SELECT * INTO STRICT application FROM advance_applications
    WHERE company_id = NEW.company_id AND id = NEW.advance_application_id;
    target := coalesce(application.purchase_invoice_id, application.sales_invoice_id);
    applied_to_invoice := coalesce(application.invoice_reduction_irr, application.amount_irr);
    revenue_change := application.amount_irr - applied_to_invoice;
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
        SELECT payable.amount_irr, payable.journal_id, payable.currency_code, payable.carrying_rate_irr
        FROM purchase_invoice_payables AS payable
        WHERE payable.company_id = source.company_id AND payable.invoice_id = application.purchase_invoice_id
          AND source.purchase_order_id = payable.order_id AND source.counterparty_id = payable.supplier_id
        UNION ALL
        SELECT receivable.amount_irr, receivable.journal_id, receivable.currency_code, receivable.carrying_rate_irr
        FROM sales_invoice_receivables AS receivable
        WHERE receivable.company_id = source.company_id AND receivable.invoice_id = application.sales_invoice_id
          AND source.sales_order_id = receivable.order_id AND source.counterparty_id = receivable.customer_id
    ) AS obligation ON true
    JOIN trade_documents AS invoice ON invoice.company_id = source.company_id AND invoice.id = target
    JOIN journal_versions AS review
      ON review.company_id = NEW.company_id AND review.journal_id = NEW.id
      AND review.version = NEW.current_version
    WHERE source.company_id = NEW.company_id AND source.id = application.settlement_id
      AND obligation.currency_code IS NOT DISTINCT FROM source.currency_code
      AND (
          (source.currency_code IS NULL AND application.original_amount IS NULL)
          OR (
              source.currency_code IS NOT NULL
              AND application.original_amount * obligation.carrying_rate_irr = applied_to_invoice
              AND application.original_amount * source.settlement_rate_irr = application.amount_irr
              AND NOT EXISTS (
                  SELECT 1 FROM fx_invoice_carrying_timeline
                  WHERE company_id = NEW.company_id AND invoice_id = target AND reversal_date IS NULL
              )
              AND (source.direction = 'payment' OR obligation.amount_irr = (
                  SELECT coalesce(sum(billed.net_irr), 0)
                  FROM sales_billed_deliveries AS billed
                  JOIN sales_dispatch_lines AS line
                    ON line.company_id = billed.company_id AND line.dispatch_line_id = billed.dispatch_line_id
                  JOIN sales_dispatch_postings AS delivery
                    ON delivery.company_id = line.company_id AND delivery.dispatch_id = line.dispatch_id
                  WHERE billed.company_id = NEW.company_id AND billed.invoice_id = target
                    AND delivery.document_date <= application.document_date
              ))
          )
      )
      AND invoice.branch_id IS NOT DISTINCT FROM source.branch_id
      AND review.branch_id IS NOT DISTINCT FROM source.branch_id
      AND review.document_date = application.document_date
      AND application.document_date >= greatest(source.settlement_date, invoice.document_date);

    IF application.delivery_journal_id IS NOT NULL AND (
        (SELECT count(*) FROM sales_billed_deliveries
         WHERE company_id = NEW.company_id AND invoice_id = target) <> 1
        OR NOT EXISTS (
        SELECT 1
        FROM sales_billed_deliveries AS billed
        JOIN sales_dispatch_lines AS line
          ON line.company_id = billed.company_id AND line.dispatch_line_id = billed.dispatch_line_id
        JOIN sales_dispatch_postings AS delivery
          ON delivery.company_id = line.company_id AND delivery.dispatch_id = line.dispatch_id
        JOIN trade_documents AS invoice
          ON invoice.company_id = billed.company_id AND invoice.id = billed.invoice_id
        WHERE billed.company_id = NEW.company_id AND billed.invoice_id = target
          AND delivery.journal_id = application.delivery_journal_id
          AND delivery.document_date = invoice.document_date
          AND delivery.document_date = application.document_date
        HAVING count(*) = 1 AND sum(billed.net_irr) = invoice_value
        )
    ) THEN
        RAISE EXCEPTION 'a historical-rate sales application requires contemporaneous single-line delivery'
            USING ERRCODE = 'check_violation';
    END IF;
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
    ), 0) > source_advance OR applied_to_invoice + coalesce((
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
        AND journal_id = NEW.id AND version = NEW.current_version)
        <> (CASE WHEN application.delivery_journal_id IS NULL THEN 2 ELSE 3 END)
       OR EXISTS (
          SELECT 1 FROM (VALUES
                (source_journal, advance_role, advance_side, application.amount_irr),
                (invoice_journal, invoice_role, invoice_side, applied_to_invoice),
                (application.delivery_journal_id, 'sales_revenue',
                    CASE WHEN revenue_change > 0 THEN 'debit' ELSE 'credit' END, abs(revenue_change))
            ) AS expected(journal_id, account_role, side, amount)
          WHERE expected.journal_id IS NOT NULL AND NOT EXISTS (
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
              AND prior.side = CASE WHEN expected.account_role = 'sales_revenue' THEN 'credit' ELSE expected.side END
              AND NOT prior.is_replacement
              AND prior.account_id::text = CASE WHEN expected.account_role = 'sales_revenue'
                  THEN witness.operation #>> '{account_mappings,sales,sales_revenue,account_id}'
                  ELSE witness.operation -> 'account_mappings' -> expected.account_role ->> 'account_id'
              END
              AND applied.amount_irr = expected.amount AND NOT applied.is_replacement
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
