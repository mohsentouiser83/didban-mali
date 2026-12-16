ALTER TABLE advance_applications DROP CONSTRAINT advance_application_sale_rate_difference;
ALTER TABLE advance_applications ADD CONSTRAINT advance_application_rate_difference CHECK (
    (invoice_reduction_irr IS NULL AND delivery_journal_id IS NULL)
    OR (invoice_reduction_irr IS NOT NULL AND invoice_reduction_irr > 0 AND scale(invoice_reduction_irr) = 0
        AND invoice_reduction_irr <> amount_irr AND original_amount IS NOT NULL
        AND ((purchase_invoice_id IS NOT NULL AND delivery_journal_id IS NULL)
             OR (sales_invoice_id IS NOT NULL AND delivery_journal_id IS NOT NULL)))
);

-- The rate-difference basis is tied to the exact receipt debits and approved
-- FIFO correction. Check the journal before posting and the effects at commit.
CREATE FUNCTION didban_purchase_advance_inventory_lines(
    company uuid, invoice_id uuid, day date, journal_id uuid, revision integer,
    invoice_value numeric, difference numeric
) RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    evidence jsonb;
    invoice_date date;
    expected_count integer;
    reviewed_count integer;
    correct_count integer;
    total_basis numeric;
    line_count integer;
BEGIN
    SELECT doc.document_date, review.operation -> 'purchase_costs'
    INTO invoice_date, evidence
    FROM trade_documents AS doc, journal_versions AS review
    WHERE doc.company_id = company AND doc.id = invoice_id
      AND review.company_id = company
      AND review.journal_id = didban_purchase_advance_inventory_lines.journal_id
      AND review.version = revision;
    IF invoice_date IS DISTINCT FROM day OR jsonb_typeof(evidence) IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'a historical purchase advance requires the invoice and receipt date'
            USING ERRCODE = 'check_violation';
    END IF;

    WITH receipt_matches AS (
        SELECT layer.id, matched.receipt_line_id, moved.journal_id AS receipt_journal_id,
               matched.quantity, matched.cleared_irr, layer.quantity AS layer_quantity,
               layer.value_irr AS base_cost, moved.document_date,
               sum(matched.cleared_irr) OVER ordering AS cumulative
        FROM purchase_invoice_allocations AS matched
        JOIN inventory_movements AS moved
          ON moved.company_id = matched.company_id AND moved.source_line_id = matched.receipt_line_id
          AND moved.movement_kind = 'purchase_receipt'
        JOIN inventory_cost_layers AS layer
          ON layer.company_id = moved.company_id AND layer.movement_id = moved.id
        WHERE matched.company_id = company
          AND matched.invoice_id = didban_purchase_advance_inventory_lines.invoice_id
        WINDOW ordering AS (ORDER BY matched.invoice_line_id, matched.receipt_line_id)
    ), verified_receipts AS (
        SELECT receipt_matches.*,
               base_cost + coalesce((
                   SELECT sum(previous.amount_irr) FROM inventory_layer_adjustments AS previous
                   WHERE previous.company_id = company AND previous.layer_id = receipt_matches.id
                     AND previous.source_kind = 'purchase_advance_application'
               ), 0) AS corrected_cost,
               floor(difference * cumulative / invoice_value + 0.5)
                 - floor(difference * (cumulative - cleared_irr) / invoice_value + 0.5) AS share
        FROM receipt_matches
        WHERE document_date = day AND quantity = layer_quantity AND cleared_irr = base_cost
          AND NOT EXISTS (
              SELECT 1 FROM inventory_layer_consumptions AS used
              WHERE used.company_id = company AND used.layer_id = receipt_matches.id
          )
    ), reviewed_costs AS (
        SELECT item.*, leg.account_id, leg.detail1_id, leg.detail2_id, leg.project_id,
               leg.cost_center_id, leg.sales_channel_id
        FROM jsonb_to_recordset(evidence) AS item(
            layer_id uuid, receipt_line_id uuid, receipt_journal_id uuid, receipt_version integer,
            receipt_position integer, amount_irr numeric, prior_cost_irr numeric
        )
        JOIN journals AS receipt
          ON receipt.company_id = company AND receipt.id = item.receipt_journal_id
          AND receipt.current_version = item.receipt_version AND receipt.posted_at IS NOT NULL
        JOIN journal_versions AS version
          ON version.company_id = receipt.company_id AND version.journal_id = receipt.id
          AND version.version = receipt.current_version
        JOIN journal_lines AS leg
          ON leg.company_id = version.company_id AND leg.journal_id = version.journal_id
          AND leg.version = version.version AND leg.position = item.receipt_position
          AND leg.side = 'debit' AND NOT leg.is_replacement
          AND leg.account_id::text = version.operation #>> '{account_mappings,inventory,account_id}'
          AND version.operation -> 'lines' -> ((leg.position - 1) / 2) ->> 'receipt_line_id'
              = item.receipt_line_id::text AND mod(leg.position, 2) = 1
    ), verified_costs AS (
        SELECT reviewed.*
        FROM verified_receipts AS basis
        JOIN reviewed_costs AS reviewed
          ON reviewed.layer_id = basis.id AND reviewed.receipt_line_id = basis.receipt_line_id
          AND reviewed.receipt_journal_id = basis.receipt_journal_id
          AND reviewed.amount_irr = basis.share AND reviewed.prior_cost_irr = basis.corrected_cost
        WHERE basis.share <> 0 AND basis.corrected_cost + basis.share > 0
    ), inventory_legs AS (
        SELECT account_id, detail1_id, detail2_id, project_id, cost_center_id, sales_channel_id,
               sum(amount_irr) AS amount_irr
        FROM verified_costs
        GROUP BY account_id, detail1_id, detail2_id, project_id, cost_center_id, sales_channel_id
    ), journal_legs AS (
        SELECT wanted.*,
            (SELECT sum(applied.amount_irr) FROM journal_lines AS applied
             WHERE applied.company_id = company
               AND applied.journal_id = didban_purchase_advance_inventory_lines.journal_id
               AND applied.version = revision AND NOT applied.is_replacement
               AND applied.side = CASE WHEN wanted.amount_irr > 0 THEN 'debit' ELSE 'credit' END
               AND (applied.account_id, applied.detail1_id, applied.detail2_id, applied.project_id,
                    applied.cost_center_id, applied.sales_channel_id) IS NOT DISTINCT FROM
                   (wanted.account_id, wanted.detail1_id, wanted.detail2_id, wanted.project_id,
                    wanted.cost_center_id, wanted.sales_channel_id)) AS posted_amount
        FROM inventory_legs AS wanted
    )
    SELECT (SELECT count(*) FROM verified_receipts WHERE share <> 0),
           (SELECT count(*) FROM verified_costs),
           (SELECT sum(cleared_irr) FROM verified_receipts),
           (SELECT sum(ceil(abs(amount_irr) / (1e24 - 1))) FROM journal_legs
            HAVING bool_and(posted_amount IS NOT DISTINCT FROM abs(amount_irr))),
           (SELECT count(DISTINCT id) FROM verified_receipts)
    INTO expected_count, reviewed_count, total_basis, line_count, correct_count;

    IF line_count IS NULL OR total_basis IS DISTINCT FROM invoice_value
       OR expected_count <> jsonb_array_length(evidence) OR reviewed_count <> expected_count
       OR correct_count <> (SELECT count(*) FROM purchase_invoice_allocations AS match
           WHERE match.company_id = company AND match.invoice_id = didban_purchase_advance_inventory_lines.invoice_id)
    THEN
        RAISE EXCEPTION 'a historical purchase advance must adjust the original available inventory'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN line_count;
END;
$$;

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
    rate_difference numeric;
    extra_lines integer := 0;
BEGIN
    SELECT * INTO STRICT application FROM advance_applications
    WHERE company_id = NEW.company_id AND id = NEW.advance_application_id;
    target := coalesce(application.purchase_invoice_id, application.sales_invoice_id);
    applied_to_invoice := coalesce(application.invoice_reduction_irr, application.amount_irr);
    rate_difference := application.amount_irr - applied_to_invoice;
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

    IF application.purchase_invoice_id IS NOT NULL AND application.invoice_reduction_irr IS NOT NULL THEN
        extra_lines := didban_purchase_advance_inventory_lines(
            NEW.company_id, target, application.document_date, NEW.id, NEW.current_version,
            invoice_value, rate_difference
        );
    ELSIF application.delivery_journal_id IS NOT NULL THEN
        extra_lines := 1;
    END IF;
    IF (SELECT count(*) FROM journal_lines WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version)
        <> 2 + extra_lines
       OR EXISTS (
          SELECT 1 FROM (VALUES
                (source_journal, advance_role, advance_side, application.amount_irr),
                (invoice_journal, invoice_role, invoice_side, applied_to_invoice),
                (application.delivery_journal_id, 'sales_revenue',
                    CASE WHEN rate_difference > 0 THEN 'debit' ELSE 'credit' END, abs(rate_difference))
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

CREATE UNIQUE INDEX inventory_purchase_advance_layer
    ON inventory_layer_adjustments (company_id, journal_id, layer_id)
    WHERE source_kind = 'purchase_advance_application';

CREATE FUNCTION didban_guard_purchase_advance_effect() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.adjustment_kind <> 'price_correction' OR NEW.amount_irr <> NEW.remaining_share_irr
       OR NEW.consumed_share_irr <> 0 OR NEW.capitalized_quantity IS NOT NULL
       OR NOT EXISTS (
          SELECT 1 FROM journals AS journal
          JOIN journal_versions AS revision ON revision.company_id = journal.company_id
            AND revision.journal_id = journal.id AND revision.version = journal.current_version
          JOIN advance_applications AS advance ON advance.company_id = journal.company_id
            AND advance.id = journal.advance_application_id
          CROSS JOIN LATERAL jsonb_to_recordset(revision.operation -> 'purchase_costs')
            AS cost(layer_id uuid, amount_irr numeric)
          WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
            AND journal.posted_at = NEW.posted_at AND journal.advance_application_id = NEW.source_document_id
            AND advance.purchase_invoice_id IS NOT NULL AND advance.invoice_reduction_irr IS NOT NULL
            AND revision.document_date = NEW.document_date
            AND cost.layer_id = NEW.layer_id AND cost.amount_irr = NEW.amount_irr
       ) THEN
        RAISE EXCEPTION 'the layer correction must match the posted purchase advance'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_purchase_advance_effect_guard
    BEFORE INSERT ON inventory_layer_adjustments FOR EACH ROW
    WHEN (NEW.source_kind = 'purchase_advance_application')
    EXECUTE FUNCTION didban_guard_purchase_advance_effect();

CREATE FUNCTION didban_require_purchase_advance_effects() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    expected integer;
BEGIN
    SELECT jsonb_array_length(revision.operation -> 'purchase_costs') INTO expected
    FROM journal_versions AS revision JOIN advance_applications AS advance
      ON advance.company_id = NEW.company_id AND advance.id = NEW.advance_application_id
    WHERE revision.company_id = NEW.company_id AND revision.journal_id = NEW.id
      AND revision.version = NEW.current_version
      AND advance.purchase_invoice_id IS NOT NULL AND advance.invoice_reduction_irr IS NOT NULL;
    IF expected IS NOT NULL AND expected <> (
        SELECT count(*) FROM inventory_layer_adjustments
        WHERE company_id = NEW.company_id AND journal_id = NEW.id
          AND source_kind = 'purchase_advance_application'
    ) THEN
        RAISE EXCEPTION 'the purchase advance and its inventory corrections must post together'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER journals_require_purchase_advance_effects
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.advance_application_id IS NOT NULL)
    EXECUTE FUNCTION didban_require_purchase_advance_effects();
