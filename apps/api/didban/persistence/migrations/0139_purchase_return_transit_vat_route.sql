-- Route purchase return VAT differences through the actual pending FIFO layer and linked journals.
CREATE OR REPLACE FUNCTION didban_purchase_cost_route(
    company uuid, root uuid, day date, amount numeric, pending_quantity numeric, pending_value numeric, pending_layer uuid
)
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
               layer.quantity - coalesce(usage.quantity, 0)
                   - CASE WHEN layer.id = pending_layer THEN pending_quantity ELSE 0 END AS on_hand,
               layer.value_irr + coalesce(correction.capitalized, 0) AS prior_cost,
               layer.value_irr + coalesce(correction.capitalized, 0) - coalesce(usage.value, 0)
                   - CASE WHEN layer.id = pending_layer THEN pending_value ELSE 0 END AS on_hand_cost
        FROM layers AS layer
        LEFT JOIN LATERAL (
            SELECT sum(issue.quantity) AS quantity, sum(issue.value_irr - issue.landed_value) AS value
            FROM issues AS issue WHERE issue.layer_id = layer.id
        ) AS usage ON true
        LEFT JOIN LATERAL (
            SELECT sum(adjustment.remaining_share_irr) AS capitalized FROM inventory_layer_adjustments AS adjustment
            WHERE adjustment.company_id = company AND adjustment.layer_id = layer.id
              AND adjustment.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat', 'purchase_return_vat_cost', 'purchase_linked_cost')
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
           OR (issue.movement_kind = 'adjustment_out' AND issue.source_kind IN ('stocktake_shortage', 'promotional_issue', 'branch_transfer_loss'))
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
        SELECT layer.quantity - coalesce((SELECT sum(quantity) FROM supplier_returns), 0)
            - pending_quantity AS quantity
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
           coalesce((SELECT sum(quantity) FROM supplier_returns), 0) + pending_quantity,
           coalesce(bool_and(valid), false)
           AND NOT EXISTS (SELECT 1 FROM allocated WHERE expense_value + share < 0)
           AND NOT EXISTS (
               SELECT 1 FROM layers WHERE document_date > day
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
    IF pending_quantity >= 0 AND pending_value >= 0 AND supported AND terminal_quantity > 0 AND terminal_quantity + returned_to_supplier = original_quantity THEN
        RETURN route;
    END IF;
    RETURN NULL;
END;
$$;


CREATE OR REPLACE FUNCTION didban_purchase_cost_route(company uuid, root uuid, day date, amount numeric, pending_quantity numeric, pending_value numeric) RETURNS jsonb LANGUAGE sql STABLE AS $$
 SELECT didban_purchase_cost_route(company, root, day, amount, pending_quantity, pending_value, root);
$$;

CREATE OR REPLACE FUNCTION didban_verify_purchase_cost_lines(
    company uuid, journal_id uuid, revision integer, day date, costs jsonb,
    pending_quantity numeric, pending_value numeric, pending_layer uuid
) RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    cost record;
    inventory record;
    use record;
    current_route jsonb;
    effect jsonb;
    adjustment jsonb;
    expense_leg jsonb;
    returned_leg jsonb;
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
                     AND previous.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat', 'purchase_return_vat_cost', 'purchase_linked_cost')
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
            AND leg.account_id::text = witness.operation->'account_mappings'->
                (CASE WHEN witness.operation->>'in_transit' = 'true' THEN 'goods_in_transit' ELSE 'inventory' END)->>'account_id'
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
        current_route := didban_purchase_cost_route(
            company, cost.layer_id, day, cost.amount_irr, pending_quantity, pending_value, coalesce(pending_layer, cost.layer_id)
        );
        IF current_route IS NULL OR (cost.route IS NOT NULL AND cost.route <> current_route)
            OR (cost.route IS NULL AND jsonb_array_length(current_route) <> 1)
        THEN
            RAISE EXCEPTION 'purchase cost must reconcile its stock and expense destinations'
                USING ERRCODE = 'check_violation';
        END IF;
        returned_leg := inventory.leg;
        IF pending_layer IS NOT NULL AND pending_layer <> cost.layer_id AND pending_value <> 0 THEN
            SELECT to_jsonb(leg) INTO returned_leg FROM inventory_cost_layers AS stock
            JOIN inventory_movements AS arrival ON arrival.company_id = stock.company_id AND arrival.id = stock.accounting_movement_id
            JOIN journals AS journal ON journal.company_id = arrival.company_id AND journal.id = arrival.journal_id AND journal.posted_at IS NOT NULL
            JOIN journal_versions AS witness ON witness.company_id = journal.company_id AND witness.journal_id = journal.id AND witness.version = journal.current_version
            JOIN journal_lines AS leg ON leg.company_id = witness.company_id AND leg.journal_id = witness.journal_id AND leg.version = witness.version
                AND leg.position = 1 AND leg.side = 'debit' AND NOT leg.is_replacement
                AND leg.account_id::text = witness.operation->>'inventory_account_id'
            WHERE stock.company_id = company AND stock.id = pending_layer AND stock.fifo_root_layer_id = cost.layer_id
                AND arrival.source_kind = 'purchase_transit_arrival' AND arrival.direction = 'in';
            IF returned_leg IS NULL THEN RAISE EXCEPTION 'returned FIFO debit evidence unavailable' USING ERRCODE = 'check_violation'; END IF;
        END IF;
        expected_legs := expected_legs || jsonb_build_array(returned_leg || jsonb_build_object('amount_irr', -pending_value));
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
                    AND original.account_id::text = CASE WHEN move.source_kind IN ('stocktake_shortage', 'promotional_issue', 'branch_transfer_loss')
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



CREATE OR REPLACE FUNCTION didban_verify_purchase_cost_lines(company uuid, journal_id uuid, revision integer, day date, costs jsonb, pending_quantity numeric, pending_value numeric) RETURNS integer LANGUAGE sql AS $$
 SELECT didban_verify_purchase_cost_lines(company, journal_id, revision, day, costs, pending_quantity, pending_value, NULL::uuid);
$$;

CREATE OR REPLACE FUNCTION didban_guard_purchase_return_posting() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source_order uuid;
    billed_quantity numeric;
    billed_value numeric;
    payable numeric;
    returned_quantity numeric;
    already_applied numeric;
    paid numeric;
    credit numeric;
    invoice_journal uuid;
    vat_reversal numeric;
    capitalized_tax numeric;
    return_revision journal_versions%ROWTYPE;
    costs jsonb;
    root_id uuid;
    root_quantity numeric;
    root_value numeric;
BEGIN
    SELECT order_id INTO source_order FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.trade.documents:' || NEW.company_id::text || ':' || source_order::text, 0
    ));
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.settlement.invoice:' || NEW.company_id::text || ':' || NEW.invoice_id::text, 0
    ));
    SELECT billed.quantity, billed.cleared_irr, invoice.amount_irr, invoice.journal_id, root.id, root.quantity, root.value_irr
    INTO billed_quantity, billed_value, payable, invoice_journal, root_id, root_quantity, root_value
    FROM purchase_invoice_allocations AS billed
    JOIN purchase_invoice_payables AS invoice
      ON invoice.company_id = billed.company_id AND invoice.invoice_id = billed.invoice_id
    JOIN trade_returns AS returned
      ON returned.company_id = invoice.company_id AND returned.source_purchase_invoice_id = invoice.invoice_id
    JOIN trade_return_lines AS line
      ON line.company_id = returned.company_id AND line.return_id = returned.id AND line.position = 1
    JOIN purchase_receipt_layers AS receipt
      ON receipt.company_id = billed.company_id AND receipt.receipt_line_id = billed.receipt_line_id
    JOIN inventory_movements AS original
      ON original.company_id = receipt.company_id AND original.source_line_id = receipt.receipt_line_id
      AND original.movement_kind = 'purchase_receipt' AND original.journal_id = receipt.journal_id
    JOIN inventory_cost_layers AS root
      ON root.company_id = original.company_id AND root.movement_id = original.id
    JOIN inventory_cost_layers AS layer ON layer.company_id = root.company_id
      AND (layer.id = root.id OR (layer.fifo_root_layer_id = root.id
        AND layer.accounting_movement_id IS NOT NULL AND layer.warehouse_id = original.warehouse_id
        AND layer.branch_id IS NOT DISTINCT FROM original.branch_id))
    JOIN journals AS entry
      ON entry.company_id = returned.company_id AND entry.purchase_return_id = returned.id
    WHERE billed.company_id = NEW.company_id AND billed.invoice_id = NEW.invoice_id
      AND billed.invoice_line_id = NEW.invoice_line_id AND billed.receipt_line_id = NEW.receipt_line_id
      AND returned.id = NEW.return_id AND returned.direction = 'purchase'
      AND line.source_line_id = NEW.invoice_line_id AND line.receipt_line_id = NEW.receipt_line_id
      AND line.quantity = NEW.quantity AND line.item_id = original.item_id
      AND returned.warehouse_id = original.warehouse_id
      AND returned.branch_id IS NOT DISTINCT FROM original.branch_id
      AND layer.id = NEW.original_layer_id AND entry.id = NEW.journal_id AND entry.posted_at IS NOT NULL;
    IF billed_quantity IS NULL THEN
        RAISE EXCEPTION 'purchase return must match its posted invoice, receipt layer and final journal'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(quantity), 0) INTO returned_quantity FROM purchase_return_postings
    WHERE company_id = NEW.company_id AND invoice_line_id = NEW.invoice_line_id
      AND receipt_line_id = NEW.receipt_line_id;
    SELECT coalesce(sum(payable_reduction_irr), 0) INTO already_applied FROM purchase_return_postings
    WHERE company_id = NEW.company_id AND invoice_id = NEW.invoice_id;
    IF didban_has_later_settlement_effect(NEW.company_id, NEW.invoice_id, (
        SELECT document_date FROM trade_returns WHERE company_id = NEW.company_id AND id = NEW.return_id
    )) THEN
        RAISE EXCEPTION 'return precedes a later settlement or its reversal'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(amount_irr), 0) INTO paid FROM settlement_allocation_timeline
    WHERE company_id = NEW.company_id AND purchase_invoice_id = NEW.invoice_id AND reversal_date IS NULL;
    credit := div(2 * billed_value * (returned_quantity + NEW.quantity) + billed_quantity,
                  2 * billed_quantity)
              - div(2 * billed_value * returned_quantity + billed_quantity, 2 * billed_quantity);
    vat_reversal := didban_require_return_vat(
        NEW.company_id, invoice_journal, NEW.journal_id, NEW.invoice_line_id, NEW.quantity, true
    );
    capitalized_tax := didban_returned_capitalized_vat(
        NEW.company_id, invoice_journal, NEW.invoice_line_id, NEW.receipt_line_id,
        billed_quantity, returned_quantity, NEW.quantity
    );
    SELECT revision.* INTO STRICT return_revision
    FROM journals AS journal JOIN journal_versions AS revision ON revision.company_id = journal.company_id
        AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id;
    costs := return_revision.operation -> 'purchase_costs';
    IF NEW.vat_cost_reallocation_irr <> 0 THEN
        IF (CASE WHEN NEW.original_layer_id = root_id THEN credit IS DISTINCT FROM didban_purchase_return_base_fifo(
               NEW.company_id, NEW.original_layer_id, NEW.quantity) ELSE billed_value * root_quantity <> root_value * billed_quantity END)
           OR (return_revision.operation ->> 'vat_cost_reallocation_irr')::numeric
               IS DISTINCT FROM NEW.vat_cost_reallocation_irr
           OR jsonb_typeof(costs) IS DISTINCT FROM 'array' OR jsonb_array_length(costs) <> 1
           OR (costs -> 0 ->> 'layer_id')::uuid IS DISTINCT FROM root_id
           OR (costs -> 0 ->> 'amount_irr')::numeric IS DISTINCT FROM NEW.vat_cost_reallocation_irr
           OR jsonb_typeof(costs -> 0 -> 'route') IS DISTINCT FROM 'array'
        THEN
            RAISE EXCEPTION 'a supplier return tax correction must match its original receipt and credit'
                USING ERRCODE = 'check_violation';
        END IF;
        PERFORM didban_verify_purchase_cost_lines(
            NEW.company_id, NEW.journal_id, return_revision.version, return_revision.document_date,
            costs, NEW.quantity, NEW.inventory_cost_irr - NEW.landed_expense_irr - NEW.landed_claim_irr, NEW.original_layer_id
        );
    ELSIF costs IS NOT NULL THEN
        RAISE EXCEPTION 'a supplier return without a tax difference has no cost reallocation'
            USING ERRCODE = 'check_violation';
    END IF;
    credit := credit + capitalized_tax;
    IF returned_quantity + NEW.quantity > billed_quantity
        OR NEW.payable_reduction_irr <> least(credit + vat_reversal, greatest(0, payable - paid - already_applied))
        OR NEW.supplier_claim_irr <> credit + vat_reversal - NEW.payable_reduction_irr
        OR NEW.inventory_cost_irr - NEW.vat_cost_reallocation_irr - NEW.landed_expense_irr - NEW.landed_claim_irr <> credit
        OR NEW.vat_irr <> vat_reversal
    THEN
        RAISE EXCEPTION 'purchase return exceeds or misstates the remaining invoice or its stock cost'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;


-- All linked reclassifications post with their exact reviewed invoice or advance version.
CREATE OR REPLACE FUNCTION didban_require_purchase_cost_reclassifications() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb; parent_source_id uuid; linked jsonb; parent_op jsonb;
BEGIN
    SELECT operation INTO op FROM journal_versions WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version;
    IF op->>'workflow' = 'purchase_cost_reclassification' THEN
        parent_source_id := (op->>'source_id')::uuid;
        SELECT revision.operation INTO parent_op FROM journals AS parent
        JOIN journal_versions AS revision ON revision.company_id = parent.company_id
            AND revision.journal_id = parent.id AND revision.version = parent.current_version
        WHERE parent.company_id = NEW.company_id AND parent.posted_at IS NOT NULL AND (
            (op->>'source_kind' = 'purchase_invoice' AND parent.purchase_invoice_id = parent_source_id)
            OR (op->>'source_kind' = 'advance_application' AND parent.advance_application_id = parent_source_id)
            OR (op->>'source_kind' = 'purchase_return' AND parent.purchase_return_id = parent_source_id));
        IF NOT EXISTS (SELECT 1 FROM jsonb_array_elements(parent_op->'linked_cost_journals') AS member
            WHERE member->>'journal_id' = NEW.id::text AND (member->>'version')::integer = NEW.current_version
                AND member->>'digest' = (SELECT digest FROM journal_versions WHERE company_id = NEW.company_id
                    AND journal_id = NEW.id AND version = NEW.current_version))
        THEN RAISE EXCEPTION 'purchase cost reclassification requires an approved parent journal' USING ERRCODE = 'check_violation'; END IF;
    ELSIF op ? 'linked_cost_journals' THEN
        FOR linked IN SELECT * FROM jsonb_array_elements(op->'linked_cost_journals') LOOP
            IF NOT EXISTS (SELECT 1 FROM journals AS child JOIN journal_versions AS revision
                ON revision.company_id = child.company_id AND revision.journal_id = child.id
                AND revision.version = child.current_version
                WHERE child.company_id = NEW.company_id AND child.id = (linked->>'journal_id')::uuid
                    AND child.posted_at IS NOT NULL AND child.current_version = (linked->>'version')::integer
                    AND revision.digest = linked->>'digest' AND revision.operation->>'workflow' = 'purchase_cost_reclassification'
                    AND revision.operation->>'draft_digest' = linked->>'draft_digest'
                    AND ((NEW.purchase_invoice_id::text = revision.operation->>'source_id'
                          AND revision.operation->>'source_kind' = 'purchase_invoice')
                        OR (NEW.advance_application_id::text = revision.operation->>'source_id'
                          AND revision.operation->>'source_kind' = 'advance_application')
                        OR (NEW.purchase_return_id::text = revision.operation->>'source_id'
                          AND revision.operation->>'source_kind' = 'purchase_return')))
            THEN RAISE EXCEPTION 'purchase cost requires the reviewed linked reclassification journals' USING ERRCODE = 'check_violation'; END IF;
        END LOOP;
    END IF;
    RETURN NULL;
END;
$$;
