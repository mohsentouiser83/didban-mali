ALTER TABLE inventory_adjustment_consumptions ADD COLUMN basis_quantity numeric
    CHECK (basis_quantity > 0 AND basis_quantity < 1e18 AND scale(basis_quantity) <= 6);

CREATE INDEX inventory_cost_layers_fifo_root_lookup
    ON inventory_cost_layers (company_id, fifo_root_layer_id) WHERE fifo_root_layer_id IS NOT NULL;

CREATE FUNCTION didban_purchase_cost_route(company uuid, root uuid, day date, amount numeric)
RETURNS jsonb LANGUAGE plpgsql STABLE AS $$
DECLARE
    route jsonb;
    original_quantity numeric;
    terminal_quantity numeric;
    returned_to_supplier numeric;
    supported boolean;
BEGIN
    WITH layers AS (
        SELECT layer.*, movement.document_date, movement.movement_kind, movement.counterpart_movement_id,
               movement.source_document_id
        FROM inventory_cost_layers AS layer
        JOIN inventory_movements AS movement
          ON movement.company_id = layer.company_id AND movement.id = layer.movement_id
        WHERE layer.company_id = company AND (layer.id = root OR layer.fifo_root_layer_id = root)
    ), issues AS (
        SELECT used.layer_id, issue.id AS movement_id, issue.posting_sequence, issue.movement_kind,
               issue.source_kind, issue.document_date, issue.journal_id, used.quantity, used.value_irr,
               coalesce(landed.value_irr, 0) AS landed_value
        FROM layers AS layer
        JOIN inventory_layer_consumptions AS used ON used.company_id = company AND used.layer_id = layer.id
        JOIN inventory_movements AS issue ON issue.company_id = used.company_id AND issue.id = used.movement_id
        LEFT JOIN LATERAL (
            SELECT sum(cost.value_irr) AS value_irr FROM inventory_landed_cost_consumptions AS cost
            WHERE cost.company_id = used.company_id AND cost.layer_id = used.layer_id
              AND cost.movement_id = used.movement_id
        ) AS landed ON true
    ), returns AS (
        SELECT child.id AS layer_id, posting.original_layer_id, posting.original_movement_id,
               child.quantity, posting.restored_cost_irr
        FROM layers AS child
        JOIN sales_return_postings AS posting ON posting.company_id = company
            AND posting.return_id = child.source_document_id AND posting.original_layer_id = child.origin_layer_id
            AND posting.quantity = child.quantity
        WHERE child.movement_kind = 'sales_return'
    ), supplier_returns AS (
        SELECT issue.layer_id, issue.movement_id, issue.quantity
        FROM issues AS issue
        JOIN inventory_movements AS movement ON movement.company_id = company AND movement.id = issue.movement_id
        JOIN purchase_return_postings AS posting ON posting.company_id = movement.company_id
            AND posting.return_id = movement.source_document_id
            AND posting.original_layer_id = issue.layer_id AND posting.quantity = issue.quantity
        WHERE issue.movement_kind = 'purchase_return' AND posting.journal_id = issue.journal_id
    ), balances AS (
        SELECT layer.id, layer.posting_sequence, layer.movement_position, layer.quantity, layer.branch_id,
               layer.quantity - coalesce(usage.quantity, 0) AS on_hand,
               layer.value_irr + coalesce(correction.capitalized, 0) AS prior_cost,
               layer.value_irr + coalesce(correction.capitalized, 0) - coalesce(usage.value, 0) AS on_hand_cost
        FROM layers AS layer
        LEFT JOIN LATERAL (
            SELECT sum(issue.quantity) AS quantity, sum(issue.value_irr - issue.landed_value) AS value
            FROM issues AS issue WHERE issue.layer_id = layer.id
        ) AS usage ON true
        LEFT JOIN LATERAL (
            SELECT sum(adjustment.remaining_share_irr) AS capitalized FROM inventory_layer_adjustments AS adjustment
            WHERE adjustment.company_id = company AND adjustment.layer_id = layer.id
              AND adjustment.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat')
        ) AS correction ON true
    ), outgoing AS (
        SELECT issue.*, issue.quantity - coalesce(returned.quantity, 0) AS outstanding,
               issue.value_irr + coalesce(corrected.value, 0) - coalesce(returned.value, 0) AS expense_value
        FROM issues AS issue
        LEFT JOIN LATERAL (
            SELECT sum(quantity) AS quantity, sum(restored_cost_irr) AS value FROM returns
            WHERE original_layer_id = issue.layer_id AND original_movement_id = issue.movement_id
        ) AS returned ON true
        LEFT JOIN LATERAL (
            SELECT sum(consumed.value_irr) AS value FROM inventory_adjustment_consumptions AS consumed
            JOIN inventory_layer_adjustments AS correction ON correction.company_id = consumed.company_id
                AND correction.id = consumed.adjustment_id
            WHERE consumed.company_id = company AND consumed.movement_id = issue.movement_id
                AND correction.layer_id = issue.layer_id
        ) AS corrected ON true
        WHERE issue.movement_kind = 'sales_issue'
           OR (issue.movement_kind = 'adjustment_out' AND issue.source_kind = 'stocktake_shortage')
    ), terminals AS (
        SELECT outgoing.layer_id, outgoing.movement_id, outgoing.posting_sequence,
               layer.posting_sequence AS layer_sequence,
               layer.movement_position, outstanding AS quantity, outgoing.expense_value
        FROM outgoing JOIN layers AS layer ON layer.id = layer_id
        WHERE outstanding > 0
        UNION ALL
        SELECT id, NULL, posting_sequence, posting_sequence, movement_position, on_hand, NULL
        FROM balances WHERE on_hand > 0
    ), cumulative AS (
        SELECT terminals.*, sum(quantity) OVER (
            ORDER BY (movement_id IS NULL), posting_sequence, layer_sequence, movement_position, layer_id
            ROWS UNBOUNDED PRECEDING
        ) AS quantity_through
        FROM terminals
    ), attributable AS (
        SELECT layer.quantity - coalesce((SELECT sum(quantity) FROM supplier_returns), 0) AS quantity
        FROM layers AS layer WHERE layer.id = root
    ), allocated AS (
        SELECT cumulative.*, didban_purchase_cost_round(amount * quantity_through, attributable.quantity) -
               didban_purchase_cost_round(
                   amount * (quantity_through - cumulative.quantity), attributable.quantity
               ) AS share
        FROM cumulative CROSS JOIN attributable WHERE attributable.quantity > 0
    ), evidence AS (
        SELECT balance.id, balance.posting_sequence, balance.movement_position,
               jsonb_build_object(
                   'layer_id', balance.id, 'prior_cost_irr', trim_scale(balance.prior_cost)::text,
                   'remaining_quantity', trim_scale(balance.on_hand)::text,
                   'remaining_share_irr', trim_scale(coalesce(sum(allocated.share) FILTER (
                       WHERE allocated.movement_id IS NULL), 0))::text,
                   'amount_irr', trim_scale(coalesce(sum(allocated.share), 0))::text,
                   'issues', coalesce(jsonb_agg(jsonb_build_object(
                       'movement_id', allocated.movement_id, 'amount_irr', trim_scale(allocated.share)::text,
                       'basis_quantity', trim_scale(allocated.quantity)::text
                   ) ORDER BY allocated.posting_sequence) FILTER (WHERE allocated.movement_id IS NOT NULL), '[]'::jsonb)
               ) AS effect,
               balance.on_hand >= 0 AND balance.on_hand_cost + coalesce(sum(allocated.share) FILTER (
                   WHERE allocated.movement_id IS NULL), 0) >= 0 AS valid
        FROM balances AS balance LEFT JOIN allocated ON allocated.layer_id = balance.id
        GROUP BY balance.id, balance.posting_sequence, balance.movement_position, balance.prior_cost,
                 balance.on_hand, balance.on_hand_cost
    )
    SELECT jsonb_agg(effect ORDER BY posting_sequence, movement_position, id),
           (SELECT quantity FROM layers WHERE id = root),
           (SELECT sum(quantity) FROM terminals),
           coalesce((SELECT sum(quantity) FROM supplier_returns), 0),
           coalesce(bool_and(valid), false)
           AND NOT EXISTS (SELECT 1 FROM allocated WHERE expense_value + share < 0)
           AND NOT EXISTS (
               SELECT 1 FROM layers WHERE document_date > day OR branch_id IS DISTINCT FROM
                   (SELECT branch_id FROM layers WHERE id = root)
           )
           AND NOT EXISTS (
               SELECT 1 FROM inventory_layer_adjustments AS adjustment
               JOIN layers ON layers.id = adjustment.layer_id
               WHERE adjustment.company_id = company AND adjustment.document_date > day
           )
           AND NOT EXISTS (
               SELECT 1 FROM issues AS issue WHERE issue.document_date > day OR NOT (
                   EXISTS (SELECT 1 FROM outgoing WHERE layer_id = issue.layer_id
                       AND movement_id = issue.movement_id AND outstanding >= 0)
                   OR EXISTS (SELECT 1 FROM supplier_returns AS returned WHERE returned.layer_id = issue.layer_id
                       AND returned.movement_id = issue.movement_id)
                   OR (issue.movement_kind IN ('transfer_out', 'quarantine', 'release') AND EXISTS (
                       SELECT 1 FROM layers AS child WHERE child.origin_layer_id = issue.layer_id
                           AND child.counterpart_movement_id = issue.movement_id AND child.quantity = issue.quantity
                   ))
               )
           )
           AND NOT EXISTS (
               SELECT 1 FROM layers AS child WHERE child.id <> root AND NOT (
                   (child.movement_kind = 'sales_return' AND EXISTS (
                       SELECT 1 FROM returns WHERE layer_id = child.id
                   ))
                   OR (child.movement_kind IN ('transfer_in', 'quarantine', 'release') AND EXISTS (
                       SELECT 1 FROM issues WHERE issues.layer_id = child.origin_layer_id
                           AND issues.movement_id = child.counterpart_movement_id
                   ))
               )
           )
    INTO route, original_quantity, terminal_quantity, returned_to_supplier, supported
    FROM evidence;
    IF supported AND terminal_quantity > 0 AND terminal_quantity + returned_to_supplier = original_quantity THEN
        RETURN route;
    END IF;
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION didban_verify_purchase_cost_lines(
    company uuid, journal_id uuid, revision integer, day date, costs jsonb
) RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    cost record;
    inventory record;
    use record;
    current_route jsonb;
    effect jsonb;
    adjustment jsonb;
    expense_leg jsonb;
    legacy_issues jsonb;
    legacy_quantity numeric;
    expected_legs jsonb := '[]'::jsonb;
    line_count integer;
BEGIN
    IF jsonb_typeof(costs) IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'purchase cost requires reviewed layer evidence' USING ERRCODE = 'check_violation';
    END IF;
    FOR cost IN SELECT * FROM jsonb_to_recordset(costs) AS item(
        layer_id uuid, receipt_line_id uuid, receipt_journal_id uuid, receipt_version integer,
        receipt_position integer, amount_irr numeric, prior_cost_irr numeric, remaining_quantity numeric,
        remaining_share_irr numeric, issues jsonb, route jsonb
    ) LOOP
        SELECT layer.quantity, move.branch_id, to_jsonb(leg) AS leg,
               layer.value_irr + coalesce((
                   SELECT sum(previous.remaining_share_irr) FROM inventory_layer_adjustments AS previous
                   WHERE previous.company_id = company AND previous.layer_id = layer.id
                     AND previous.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat')
               ), 0) AS prior_cost
        INTO inventory
        FROM inventory_cost_layers AS layer
        JOIN inventory_movements AS move ON move.company_id = layer.company_id AND move.id = layer.movement_id
        JOIN journals AS receipt ON receipt.company_id = move.company_id AND receipt.id = move.journal_id
            AND receipt.posted_at IS NOT NULL AND receipt.current_version = cost.receipt_version
        JOIN journal_versions AS witness ON witness.company_id = receipt.company_id
            AND witness.journal_id = receipt.id AND witness.version = receipt.current_version
        JOIN journal_lines AS leg ON leg.company_id = witness.company_id AND leg.journal_id = witness.journal_id
            AND leg.version = witness.version AND leg.position = cost.receipt_position
            AND leg.side = 'debit' AND NOT leg.is_replacement
            AND leg.account_id::text = witness.operation #>> '{account_mappings,inventory,account_id}'
        WHERE layer.company_id = company AND layer.id = cost.layer_id AND move.movement_kind = 'purchase_receipt'
            AND move.document_date <= day AND move.source_line_id = cost.receipt_line_id
            AND receipt.id = cost.receipt_journal_id AND mod(leg.position, 2) = 1
            AND witness.operation -> 'lines' -> ((leg.position - 1) / 2) ->> 'receipt_line_id'
                = cost.receipt_line_id::text;
        IF NOT FOUND OR inventory.prior_cost IS DISTINCT FROM cost.prior_cost_irr
            OR cost.amount_irr IS NULL OR cost.amount_irr = 0 OR scale(cost.amount_irr) <> 0
            OR NOT EXISTS (SELECT 1 FROM journal_versions AS approved
                WHERE approved.company_id = company AND approved.journal_id = didban_verify_purchase_cost_lines.journal_id
                  AND approved.version = revision AND approved.document_date = day
                  AND approved.branch_id IS NOT DISTINCT FROM inventory.branch_id)
        THEN
            RAISE EXCEPTION 'purchase cost must use verified receipt evidence' USING ERRCODE = 'check_violation';
        END IF;
        current_route := didban_purchase_cost_route(company, cost.layer_id, day, cost.amount_irr);
        IF current_route IS NULL OR (cost.route IS NOT NULL AND cost.route <> current_route)
            OR (cost.route IS NULL AND jsonb_array_length(current_route) <> 1)
        THEN
            RAISE EXCEPTION 'purchase cost must reconcile its stock and expense destinations'
                USING ERRCODE = 'check_violation';
        END IF;
        legacy_issues := '[]'::jsonb;
        legacy_quantity := 0;
        FOR effect IN SELECT * FROM jsonb_array_elements(current_route) LOOP
            legacy_quantity := legacy_quantity + (effect ->> 'remaining_quantity')::numeric;
            expected_legs := expected_legs || jsonb_build_array(
                inventory.leg || jsonb_build_object('amount_irr', effect ->> 'remaining_share_irr')
            );
            FOR adjustment IN SELECT * FROM jsonb_array_elements(effect -> 'issues') LOOP
                legacy_quantity := legacy_quantity + (adjustment ->> 'basis_quantity')::numeric;
                SELECT to_jsonb(original) INTO expense_leg
                FROM inventory_movements AS move
                JOIN journals AS journal ON journal.company_id = move.company_id AND journal.id = move.journal_id
                    AND journal.posted_at IS NOT NULL
                JOIN journal_versions AS witness ON witness.company_id = journal.company_id
                    AND witness.journal_id = journal.id AND witness.version = journal.current_version
                JOIN journal_lines AS original ON original.company_id = witness.company_id
                    AND original.journal_id = witness.journal_id AND original.version = witness.version
                    AND original.side = 'debit' AND NOT original.is_replacement
                    AND original.account_id::text = CASE WHEN move.source_kind = 'stocktake_shortage'
                        THEN witness.operation ->> 'expense_account_id'
                        ELSE witness.operation #>> '{account_mappings,sales,cogs,account_id}' END
                WHERE move.company_id = company AND move.id = (adjustment ->> 'movement_id')::uuid
                    AND (cost.route IS NOT NULL OR move.movement_kind = 'sales_issue')
                ORDER BY original.position LIMIT 1;
                IF expense_leg IS NULL THEN
                    RAISE EXCEPTION 'purchase cost must use the original issue expense' USING ERRCODE = 'check_violation';
                END IF;
                expected_legs := expected_legs || jsonb_build_array(
                    expense_leg || jsonb_build_object('amount_irr', adjustment ->> 'amount_irr')
                );
                legacy_issues := legacy_issues || jsonb_build_array(jsonb_build_object(
                    'movement_id', adjustment ->> 'movement_id', 'amount_irr', adjustment ->> 'amount_irr',
                    'journal_id', expense_leg ->> 'journal_id', 'position', expense_leg -> 'position',
                    'version', expense_leg -> 'version'
                ));
            END LOOP;
        END LOOP;
        IF cost.route IS NULL AND (
            legacy_quantity <> inventory.quantity
            OR coalesce(cost.issues, '[]'::jsonb) <> legacy_issues
            OR coalesce(cost.remaining_share_irr, cost.amount_irr) <> (effect ->> 'remaining_share_irr')::numeric
            OR (legacy_issues <> '[]'::jsonb
                AND cost.remaining_quantity IS DISTINCT FROM (effect ->> 'remaining_quantity')::numeric)
        ) THEN
            RAISE EXCEPTION 'purchase cost must match the reviewed stock issues' USING ERRCODE = 'check_violation';
        END IF;
    END LOOP;

    WITH expected AS (
        SELECT account_id, detail1_id, detail2_id, project_id, cost_center_id, sales_channel_id,
               sum(amount_irr) AS amount
        FROM jsonb_to_recordset(expected_legs) AS leg(
            account_id uuid, detail1_id uuid, detail2_id uuid, project_id uuid,
            cost_center_id uuid, sales_channel_id uuid, amount_irr numeric
        )
        GROUP BY account_id, detail1_id, detail2_id, project_id, cost_center_id, sales_channel_id
        HAVING sum(amount_irr) <> 0
    )
    SELECT coalesce(sum(ceil(abs(amount) / (1e24 - 1))), 0) INTO line_count
    FROM expected
    HAVING coalesce(bool_and(abs(amount) = (
        SELECT coalesce(sum(applied.amount_irr), 0) FROM journal_lines AS applied
        WHERE applied.company_id = company AND applied.journal_id = didban_verify_purchase_cost_lines.journal_id
          AND applied.version = revision AND NOT applied.is_replacement
          AND applied.side = CASE WHEN expected.amount > 0 THEN 'debit' ELSE 'credit' END
          AND (applied.account_id, applied.detail1_id, applied.detail2_id, applied.project_id,
               applied.cost_center_id, applied.sales_channel_id) IS NOT DISTINCT FROM
              (expected.account_id, expected.detail1_id, expected.detail2_id, expected.project_id,
               expected.cost_center_id, expected.sales_channel_id)
    )), true);
    IF line_count IS NULL THEN
        RAISE EXCEPTION 'purchase cost journal must match its original ledger accounts' USING ERRCODE = 'check_violation';
    END IF;
    RETURN line_count;
END;
$$;

CREATE FUNCTION didban_purchase_cost_effect_rows(evidence jsonb)
RETURNS TABLE(layer_id uuid, amount numeric, remaining numeric, basis numeric, issues jsonb)
LANGUAGE sql IMMUTABLE AS $$
    SELECT (effect ->> 'layer_id')::uuid, (effect ->> 'amount_irr')::numeric,
           coalesce(effect ->> 'remaining_share_irr', effect ->> 'amount_irr')::numeric,
           CASE WHEN (effect ->> 'remaining_share_irr')::numeric <> 0
                THEN (effect ->> 'remaining_quantity')::numeric END,
           effect -> 'issues'
    FROM jsonb_array_elements(evidence) AS receipt
    CROSS JOIN LATERAL jsonb_array_elements(coalesce(receipt -> 'route', jsonb_build_array(receipt))) AS effect
    WHERE (effect ->> 'amount_irr')::numeric <> 0;
$$;

CREATE FUNCTION didban_guard_receipt_cost_effect() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.adjustment_kind <> 'price_correction' OR NOT EXISTS (
        SELECT 1 FROM journals AS journal
        JOIN journal_versions AS revision ON revision.company_id = journal.company_id
            AND revision.journal_id = journal.id AND revision.version = journal.current_version
        LEFT JOIN advance_applications AS advance ON advance.company_id = journal.company_id
            AND advance.id = journal.advance_application_id
        CROSS JOIN LATERAL didban_purchase_cost_effect_rows(revision.operation -> 'purchase_costs') AS cost
        WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
            AND journal.posted_at = NEW.posted_at AND revision.document_date = NEW.document_date
            AND cost.layer_id = NEW.layer_id AND cost.amount = NEW.amount_irr
            AND cost.remaining = NEW.remaining_share_irr
            AND cost.basis IS NOT DISTINCT FROM NEW.capitalized_quantity
            AND (
                (NEW.source_kind = 'purchase_advance_application'
                 AND advance.id = NEW.source_document_id
                 AND advance.purchase_invoice_id IS NOT NULL AND advance.invoice_reduction_irr IS NOT NULL)
                OR (NEW.source_kind = 'purchase_nonrecoverable_vat'
                    AND journal.purchase_invoice_id = NEW.source_document_id
                    AND revision.operation #>> '{vat,capitalized}' = 'true' AND NEW.amount_irr > 0)
            )
    ) THEN
        RAISE EXCEPTION 'the layer correction must match the approved purchase cost'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER inventory_purchase_vat_layer_guard ON inventory_layer_adjustments;
DROP TRIGGER inventory_purchase_advance_effect_guard ON inventory_layer_adjustments;
DROP FUNCTION didban_guard_purchase_vat_layer();
DROP FUNCTION didban_guard_purchase_advance_effect();
CREATE TRIGGER inventory_receipt_cost_effect_guard
    BEFORE INSERT ON inventory_layer_adjustments FOR EACH ROW
    WHEN (NEW.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat'))
    EXECUTE FUNCTION didban_guard_receipt_cost_effect();

CREATE OR REPLACE FUNCTION didban_guard_purchase_cost_issue() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    issue_evidence jsonb;
BEGIN
    SELECT cost.issues INTO issue_evidence
    FROM inventory_layer_adjustments AS adjustment
    JOIN journals AS journal ON journal.company_id = adjustment.company_id AND journal.id = adjustment.journal_id
    JOIN journal_versions AS revision ON revision.company_id = journal.company_id
        AND revision.journal_id = journal.id AND revision.version = journal.current_version
    CROSS JOIN LATERAL didban_purchase_cost_effect_rows(revision.operation -> 'purchase_costs') AS cost
    WHERE adjustment.company_id = NEW.company_id AND adjustment.id = NEW.adjustment_id
        AND adjustment.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat')
        AND cost.layer_id = adjustment.layer_id;
    IF FOUND THEN
        IF NOT EXISTS (
            SELECT 1 FROM jsonb_to_recordset(issue_evidence) AS issue(
                movement_id uuid, amount_irr numeric, basis_quantity numeric
            )
            WHERE issue.movement_id = NEW.movement_id AND issue.amount_irr = NEW.value_irr
                AND issue.basis_quantity IS NOT DISTINCT FROM NEW.basis_quantity
        ) THEN
            RAISE EXCEPTION 'the stock issue correction must match the reviewed cost' USING ERRCODE = 'check_violation';
        END IF;
    ELSIF NEW.basis_quantity IS NOT NULL THEN
        RAISE EXCEPTION 'an issue basis requires an approved purchase cost' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION didban_require_purchase_cost_effects(
    company uuid, journal uuid, source text, evidence jsonb
) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT count(*) FROM didban_purchase_cost_effect_rows(evidence)) <> (
        SELECT count(*) FROM inventory_layer_adjustments AS adjustment
        WHERE adjustment.company_id = company AND adjustment.journal_id = journal
          AND adjustment.source_kind = source
    ) OR EXISTS (
        SELECT 1 FROM inventory_layer_adjustments AS adjustment
        WHERE adjustment.company_id = company AND adjustment.journal_id = journal
          AND adjustment.source_kind = source AND adjustment.consumed_share_irr <> coalesce((
              SELECT sum(issue.value_irr) FROM inventory_adjustment_consumptions AS issue
              WHERE issue.company_id = company AND issue.adjustment_id = adjustment.id
          ), 0)
    ) THEN
        RAISE EXCEPTION 'the purchase cost and its FIFO corrections must post together'
            USING ERRCODE = 'check_violation';
    END IF;
END;
$$;

CREATE FUNCTION didban_sales_return_cost(
    company uuid, original_movement uuid, original_layer uuid, original_quantity numeric,
    original_cost numeric, earlier numeric, returned_now numeric
) RETURNS numeric LANGUAGE sql STABLE AS $$
    WITH corrected AS (
        SELECT coalesce(min(issue.basis_quantity), original_quantity) AS basis,
               original_cost + coalesce(sum(issue.value_irr), 0) AS total_cost
        FROM inventory_adjustment_consumptions AS issue
        JOIN inventory_layer_adjustments AS adjustment ON adjustment.company_id = issue.company_id
            AND adjustment.id = issue.adjustment_id
        WHERE issue.company_id = company AND issue.movement_id = original_movement
            AND adjustment.layer_id = original_layer
            AND adjustment.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat')
    ), returns AS (
        SELECT posting.restored_cost_irr, sum(posting.quantity) OVER (ORDER BY move.posting_sequence) AS returned
        FROM sales_return_postings AS posting
        JOIN inventory_movements AS move ON move.company_id = posting.company_id
            AND move.source_document_id = posting.return_id AND move.journal_id = posting.journal_id
            AND move.movement_kind = 'sales_return'
        WHERE posting.company_id = company AND posting.original_movement_id = original_movement
            AND posting.original_layer_id = original_layer
    ), balance AS (
        SELECT basis, earlier - (original_quantity - basis) AS prior,
            total_cost - coalesce((
                SELECT sum(restored_cost_irr) FROM returns WHERE returned <= original_quantity - basis
            ), 0) AS remaining_cost
        FROM corrected
    )
    SELECT didban_purchase_cost_round(remaining_cost * (prior + returned_now), basis)
           - didban_purchase_cost_round(remaining_cost * prior, basis) FROM balance;
$$;

CREATE OR REPLACE FUNCTION didban_guard_sales_return_posting() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source_order uuid;
    original_quantity numeric;
    original_cost numeric;
    billed_quantity numeric;
    billed_value numeric;
    receivable numeric;
    returned_quantity numeric;
    already_applied numeric;
    paid numeric;
    returned_cost_quantity numeric;
    credit numeric;
    invoice_rate numeric;
    active_rate numeric;
    last_revaluation date;
    revaluation_delta numeric;
    return_date date;
    expected_reduction numeric;
    expected_customer_credit numeric;
    expected_credit_original numeric;
    invoice_journal uuid;
    vat_reversal numeric;
    return_currency text;
    credit_rate numeric;
BEGIN
    SELECT order_id INTO source_order FROM sales_invoice_receivables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || NEW.invoice_id::text, 0
    ));
    SELECT sale.quantity, sale.value_irr, billed.quantity, billed.net_irr, invoice.amount_irr,
           invoice.carrying_rate_irr, returned.document_date, invoice.currency_code, invoice.journal_id
    INTO original_quantity, original_cost, billed_quantity, billed_value, receivable,
         invoice_rate, return_date, return_currency, invoice_journal
    FROM inventory_layer_consumptions AS sale
    JOIN inventory_movements AS issue ON issue.company_id = sale.company_id AND issue.id = sale.movement_id
    JOIN sales_billed_deliveries AS billed
      ON billed.company_id = issue.company_id AND billed.dispatch_line_id = issue.source_line_id
    JOIN sales_invoice_receivables AS invoice
      ON invoice.company_id = billed.company_id AND invoice.invoice_id = billed.invoice_id
    JOIN trade_returns AS returned
      ON returned.company_id = invoice.company_id AND returned.source_invoice_id = invoice.invoice_id
    JOIN trade_return_lines AS line
      ON line.company_id = returned.company_id AND line.return_id = returned.id AND line.position = 1
    JOIN journals AS entry ON entry.company_id = returned.company_id AND entry.sales_return_id = returned.id
    WHERE sale.company_id = NEW.company_id AND sale.movement_id = NEW.original_movement_id
      AND sale.layer_id = NEW.original_layer_id AND issue.movement_kind = 'sales_issue'
      AND billed.invoice_id = NEW.invoice_id AND billed.invoice_line_id = NEW.invoice_line_id
      AND billed.dispatch_line_id = NEW.dispatch_line_id AND returned.id = NEW.return_id
      AND line.source_line_id = NEW.invoice_line_id AND line.dispatch_line_id = NEW.dispatch_line_id
      AND line.quantity = NEW.quantity AND line.item_id = issue.item_id
      AND entry.id = NEW.journal_id AND entry.posted_at IS NOT NULL;
    IF original_quantity IS NULL THEN
        RAISE EXCEPTION 'return posting must match its invoice, original issue and final journal'
            USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (
        SELECT 1 FROM inventory_adjustment_consumptions AS used
        JOIN inventory_layer_adjustments AS adjustment ON adjustment.company_id = used.company_id
            AND adjustment.id = used.adjustment_id
        WHERE used.company_id = NEW.company_id AND used.movement_id = NEW.original_movement_id
            AND adjustment.layer_id = NEW.original_layer_id AND adjustment.document_date > return_date
    ) THEN
        RAISE EXCEPTION 'a sales return cannot precede a later purchase cost' USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(quantity), 0) INTO returned_quantity FROM sales_return_postings
    WHERE company_id = NEW.company_id AND invoice_line_id = NEW.invoice_line_id
      AND dispatch_line_id = NEW.dispatch_line_id;
    SELECT coalesce(sum(quantity), 0) INTO returned_cost_quantity FROM sales_return_postings
    WHERE company_id = NEW.company_id AND original_movement_id = NEW.original_movement_id
      AND original_layer_id = NEW.original_layer_id;
    SELECT coalesce(sum(receivable_reduction_irr), 0) INTO already_applied FROM sales_return_postings
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    IF didban_has_later_settlement_effect(NEW.company_id, NEW.invoice_id, (
        SELECT document_date FROM trade_returns WHERE company_id = NEW.company_id AND id = NEW.return_id
    )) THEN
        RAISE EXCEPTION 'return precedes a later settlement or its reversal'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(amount_irr), 0) INTO paid FROM settlement_allocation_timeline
    WHERE company_id = NEW.company_id AND sales_invoice_id = NEW.invoice_id AND reversal_date IS NULL;
    SELECT paid + coalesce(sum(target_amount_irr), 0) INTO paid FROM foreign_return_credit_timeline
    WHERE company_id = NEW.company_id AND target_invoice_id = NEW.invoice_id AND reversal_date IS NULL;
    credit := div(2 * billed_value * (returned_quantity + NEW.quantity) + billed_quantity,
                  2 * billed_quantity)
              - div(2 * billed_value * returned_quantity + billed_quantity, 2 * billed_quantity);
    vat_reversal := didban_require_return_vat(
        NEW.company_id, invoice_journal, NEW.journal_id, NEW.invoice_line_id, NEW.quantity, false
    );
    IF NEW.vat_irr <> vat_reversal THEN
        RAISE EXCEPTION 'a sales return must reverse its original VAT share'
            USING ERRCODE = 'check_violation';
    END IF;
    IF invoice_rate IS NULL THEN
        credit := credit + vat_reversal;
        IF NEW.original_amount IS NOT NULL THEN
            RAISE EXCEPTION 'a rial return does not carry an original currency amount'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_reduction := least(credit, greatest(0, receivable - paid - already_applied));
        expected_customer_credit := credit - expected_reduction;
    ELSE
        SELECT rate_irr, revalued_on, sum(delta_irr) OVER ()
        INTO active_rate, last_revaluation, revaluation_delta
        FROM fx_invoice_carrying_timeline
        WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id AND reversal_date IS NULL
        ORDER BY revalued_on DESC, journal_id DESC LIMIT 1;
        active_rate := coalesce(active_rate, invoice_rate);
        IF last_revaluation >= return_date
            OR NEW.original_amount * invoice_rate IS DISTINCT FROM credit
            OR NEW.original_sale_value_irr IS DISTINCT FROM credit
            OR NEW.original_amount IS NULL
        THEN
            RAISE EXCEPTION 'a foreign return requires the matching original invoice amount'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_reduction := least(NEW.original_amount * active_rate, greatest(0,
            receivable + coalesce(revaluation_delta, 0) - paid - already_applied
        ));
        expected_credit_original := coalesce(NEW.credit_original_amount, 0);
        IF (NEW.original_amount - expected_credit_original) * active_rate <> expected_reduction
        THEN
            RAISE EXCEPTION 'a foreign return must first reduce the open receivable'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_customer_credit := 0;
        IF expected_credit_original > 0 THEN
            SELECT rate.rate_irr INTO credit_rate
            FROM currency_rates AS rate JOIN company_currencies AS config
              ON config.company_id = rate.company_id AND config.code = rate.currency_code
              AND config.default_rate_source = rate.source
            WHERE rate.company_id = NEW.company_id AND rate.currency_code = return_currency
              AND rate.effective_date = return_date AND rate.version = NEW.credit_rate_version
              AND NOT rate.is_manual;
            IF credit_rate IS NULL OR NEW.credit_rate_irr IS DISTINCT FROM credit_rate
               OR NEW.credit_currency_code IS DISTINCT FROM return_currency
               OR NEW.credit_rate_date IS DISTINCT FROM return_date THEN
                RAISE EXCEPTION 'foreign return credit requires an evidenced transaction-date rate'
                    USING ERRCODE = 'check_violation';
            END IF;
            expected_customer_credit := expected_credit_original * credit_rate;
        END IF;
    END IF;
    IF returned_quantity + NEW.quantity > billed_quantity
        OR returned_cost_quantity + NEW.quantity > original_quantity
        OR NEW.receivable_reduction_irr <> expected_reduction
        OR NEW.customer_credit_irr <> expected_customer_credit
        OR NEW.restored_cost_irr IS DISTINCT FROM didban_sales_return_cost(
            NEW.company_id, NEW.original_movement_id, NEW.original_layer_id, original_quantity,
            original_cost, returned_cost_quantity, NEW.quantity
        )
    THEN
        RAISE EXCEPTION 'sales return exceeds or misstates the remaining invoice or cost evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
