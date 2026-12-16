CREATE FUNCTION didban_purchase_cost_round(numerator numeric, denominator numeric)
RETURNS numeric LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT div(numerator, denominator)
        + CASE WHEN 2 * mod(numerator, denominator) >= denominator THEN 1
               WHEN 2 * mod(numerator, denominator) < -denominator THEN -1 ELSE 0 END;
$$;

CREATE FUNCTION didban_verify_purchase_cost_lines(
    company uuid, journal_id uuid, revision integer, day date, costs jsonb
) RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    cost record;
    inventory record;
    use record;
    issue jsonb;
    quantity_used numeric;
    consumed_amount numeric;
    previous_amount numeric;
    issue_count integer;
    expected_legs jsonb := '[]'::jsonb;
    line_count integer;
BEGIN
    IF jsonb_typeof(costs) IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'purchase cost requires reviewed layer evidence' USING ERRCODE = 'check_violation';
    END IF;
    FOR cost IN SELECT * FROM jsonb_to_recordset(costs) AS item(
        layer_id uuid, receipt_line_id uuid, receipt_journal_id uuid, receipt_version integer,
        receipt_position integer, amount_irr numeric, prior_cost_irr numeric, remaining_quantity numeric,
        remaining_share_irr numeric, issues jsonb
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
            OR EXISTS (SELECT 1 FROM inventory_layer_adjustments AS adjustment
                WHERE adjustment.company_id = company AND adjustment.layer_id = cost.layer_id
                  AND adjustment.document_date > day)
            OR EXISTS (SELECT 1 FROM inventory_cost_layers AS child
                WHERE child.company_id = company AND child.fifo_root_layer_id = cost.layer_id)
            OR NOT EXISTS (SELECT 1 FROM journal_versions AS approved
                WHERE approved.company_id = company AND approved.journal_id = didban_verify_purchase_cost_lines.journal_id
                  AND approved.version = revision AND approved.document_date = day
                  AND approved.branch_id IS NOT DISTINCT FROM inventory.branch_id)
        THEN
            RAISE EXCEPTION 'purchase cost must use verified receipt evidence' USING ERRCODE = 'check_violation';
        END IF;
        quantity_used := 0;
        previous_amount := 0;
        issue_count := 0;
        FOR use IN
            SELECT consumed.quantity, move.id, move.movement_kind, move.document_date,
                   to_jsonb(leg) AS leg
            FROM inventory_layer_consumptions AS consumed
            JOIN inventory_movements AS move ON move.company_id = consumed.company_id AND move.id = consumed.movement_id
            LEFT JOIN journals AS dispatch ON dispatch.company_id = move.company_id AND dispatch.id = move.journal_id
                AND dispatch.posted_at IS NOT NULL
            LEFT JOIN journal_versions AS witness ON witness.company_id = dispatch.company_id
                AND witness.journal_id = dispatch.id AND witness.version = dispatch.current_version
            LEFT JOIN LATERAL (
                SELECT original.* FROM journal_lines AS original
                WHERE original.company_id = witness.company_id AND original.journal_id = witness.journal_id
                  AND original.version = witness.version AND original.side = 'debit' AND NOT original.is_replacement
                  AND original.account_id::text = witness.operation #>> '{account_mappings,sales,cogs,account_id}'
                ORDER BY original.position LIMIT 1
            ) AS leg ON true
            WHERE consumed.company_id = company AND consumed.layer_id = cost.layer_id
            ORDER BY move.posting_sequence, move.id
        LOOP
            issue := cost.issues -> issue_count;
            issue_count := issue_count + 1;
            quantity_used := quantity_used + use.quantity;
            consumed_amount := didban_purchase_cost_round(cost.amount_irr * quantity_used, inventory.quantity);
            IF use.movement_kind <> 'sales_issue' OR use.document_date > day OR use.leg IS NULL
                OR issue ->> 'movement_id' IS DISTINCT FROM use.id::text
                OR issue ->> 'journal_id' IS DISTINCT FROM use.leg ->> 'journal_id'
                OR issue ->> 'version' IS DISTINCT FROM use.leg ->> 'version'
                OR issue ->> 'position' IS DISTINCT FROM use.leg ->> 'position'
                OR (issue ->> 'amount_irr')::numeric IS DISTINCT FROM consumed_amount - previous_amount
            THEN
                RAISE EXCEPTION 'purchase cost must follow the original stock issues' USING ERRCODE = 'check_violation';
            END IF;
            expected_legs := expected_legs || jsonb_build_array(
                use.leg || jsonb_build_object('amount_irr', consumed_amount - previous_amount)
            );
            previous_amount := consumed_amount;
        END LOOP;
        IF quantity_used > inventory.quantity OR issue_count <> coalesce(jsonb_array_length(cost.issues), 0)
            OR (issue_count > 0 AND cost.remaining_quantity IS DISTINCT FROM inventory.quantity - quantity_used)
            OR coalesce(cost.remaining_share_irr, cost.amount_irr) IS DISTINCT FROM cost.amount_irr - previous_amount
        THEN
            RAISE EXCEPTION 'purchase cost must reconcile stock and issued quantities' USING ERRCODE = 'check_violation';
        END IF;
        expected_legs := expected_legs || jsonb_build_array(
            inventory.leg || jsonb_build_object('amount_irr', cost.amount_irr - previous_amount)
        );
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

CREATE OR REPLACE FUNCTION didban_purchase_advance_inventory_lines(
    company uuid, invoice_id uuid, day date, journal_id uuid, revision integer,
    invoice_value numeric, difference numeric
) RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    evidence jsonb;
    invoice_date date;
    advance_date date;
    receipt_basis numeric;
    checked integer;
    expected integer;
    matches integer;
BEGIN
    SELECT doc.document_date, payment.settlement_date, review.operation -> 'purchase_costs'
    INTO invoice_date, advance_date, evidence
    FROM trade_documents AS doc, journal_versions AS review
    JOIN journals AS journal ON journal.company_id = review.company_id AND journal.id = review.journal_id
    JOIN advance_applications AS advance ON advance.company_id = journal.company_id
        AND advance.id = journal.advance_application_id
    JOIN settlements AS payment ON payment.company_id = advance.company_id AND payment.id = advance.settlement_id
    WHERE doc.company_id = company AND doc.id = invoice_id
      AND review.company_id = company
      AND review.journal_id = didban_purchase_advance_inventory_lines.journal_id
      AND review.version = revision;
    IF invoice_date IS NULL OR invoice_date > day OR jsonb_typeof(evidence) IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'purchase advance requires a reviewed invoice' USING ERRCODE = 'check_violation';
    END IF;
    WITH receipts AS (
        SELECT layer.id, matched.receipt_line_id, matched.cleared_irr,
               sum(matched.cleared_irr) OVER (ORDER BY matched.invoice_line_id, matched.receipt_line_id) AS cumulative
        FROM purchase_invoice_allocations AS matched
        JOIN inventory_movements AS move ON move.company_id = matched.company_id
            AND move.source_line_id = matched.receipt_line_id AND move.movement_kind = 'purchase_receipt'
        JOIN inventory_cost_layers AS layer ON layer.company_id = move.company_id AND layer.movement_id = move.id
        WHERE matched.company_id = company
          AND matched.invoice_id = didban_purchase_advance_inventory_lines.invoice_id
          AND move.document_date BETWEEN advance_date AND day
          AND matched.quantity = layer.quantity AND matched.cleared_irr = layer.value_irr
    ), shares AS (
        SELECT *, didban_purchase_cost_round(difference * cumulative, invoice_value)
            - didban_purchase_cost_round(difference * (cumulative - cleared_irr), invoice_value) AS amount
        FROM receipts
    )
    SELECT sum(cleared_irr), count(DISTINCT id), count(*) FILTER (WHERE amount <> 0),
        (SELECT count(*) FROM shares JOIN jsonb_to_recordset(evidence) AS item(
            layer_id uuid, receipt_line_id uuid, amount_irr numeric
        ) ON item.layer_id = shares.id AND item.receipt_line_id = shares.receipt_line_id
             AND item.amount_irr = shares.amount AND shares.amount <> 0)
    INTO receipt_basis, matches, expected, checked
    FROM shares;
    IF receipt_basis IS DISTINCT FROM invoice_value OR expected <> jsonb_array_length(evidence)
        OR checked <> expected OR matches <> (SELECT count(*) FROM purchase_invoice_allocations AS match
            WHERE match.company_id = company AND match.invoice_id = didban_purchase_advance_inventory_lines.invoice_id)
    THEN
        RAISE EXCEPTION 'purchase advance must adjust the original matched receipts' USING ERRCODE = 'check_violation';
    END IF;
    RETURN didban_verify_purchase_cost_lines(company, journal_id, revision, day, evidence);
END;
$$;

CREATE OR REPLACE FUNCTION didban_guard_purchase_advance_effect() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.adjustment_kind <> 'price_correction' OR NOT EXISTS (
          SELECT 1 FROM journals AS journal
          JOIN journal_versions AS revision ON revision.company_id = journal.company_id
            AND revision.journal_id = journal.id AND revision.version = journal.current_version
          JOIN advance_applications AS advance ON advance.company_id = journal.company_id
            AND advance.id = journal.advance_application_id
          CROSS JOIN LATERAL jsonb_to_recordset(revision.operation -> 'purchase_costs') AS cost(
              layer_id uuid, amount_irr numeric, remaining_share_irr numeric, remaining_quantity numeric
          )
          WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
            AND journal.posted_at = NEW.posted_at AND journal.advance_application_id = NEW.source_document_id
            AND advance.purchase_invoice_id IS NOT NULL AND advance.invoice_reduction_irr IS NOT NULL
            AND revision.document_date = NEW.document_date
            AND cost.layer_id = NEW.layer_id AND cost.amount_irr = NEW.amount_irr
            AND NEW.remaining_share_irr = coalesce(cost.remaining_share_irr, cost.amount_irr)
            AND NEW.capitalized_quantity IS NOT DISTINCT FROM
                CASE WHEN NEW.remaining_share_irr <> 0 THEN cost.remaining_quantity END
       ) THEN
        RAISE EXCEPTION 'the layer correction must match the posted purchase advance'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION didban_guard_purchase_cost_issue() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    evidence jsonb;
BEGIN
    SELECT cost -> 'issues' INTO evidence
    FROM inventory_layer_adjustments AS adjustment
    JOIN journals AS journal ON journal.company_id = adjustment.company_id AND journal.id = adjustment.journal_id
    JOIN journal_versions AS revision ON revision.company_id = journal.company_id
        AND revision.journal_id = journal.id AND revision.version = journal.current_version
    CROSS JOIN LATERAL jsonb_array_elements(revision.operation -> 'purchase_costs') AS cost
    WHERE adjustment.company_id = NEW.company_id AND adjustment.id = NEW.adjustment_id
        AND adjustment.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat')
        AND cost ->> 'layer_id' = adjustment.layer_id::text;
    IF FOUND AND NOT EXISTS (
        SELECT 1 FROM jsonb_to_recordset(evidence) AS issue(movement_id uuid, amount_irr numeric)
        WHERE issue.movement_id = NEW.movement_id AND issue.amount_irr = NEW.value_irr
    ) THEN
        RAISE EXCEPTION 'the stock issue correction must match the reviewed cost' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_purchase_cost_issue_guard BEFORE INSERT ON inventory_adjustment_consumptions
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_cost_issue();

CREATE FUNCTION didban_require_purchase_cost_effects(
    company uuid, journal uuid, source text, evidence jsonb
) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    IF coalesce(jsonb_array_length(evidence), 0) <> (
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

CREATE OR REPLACE FUNCTION didban_require_purchase_advance_effects() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM didban_require_purchase_cost_effects(
        NEW.company_id, NEW.id, 'purchase_advance_application', revision.operation -> 'purchase_costs'
    )
    FROM journal_versions AS revision JOIN advance_applications AS advance
      ON advance.company_id = NEW.company_id AND advance.id = NEW.advance_application_id
    WHERE revision.company_id = NEW.company_id AND revision.journal_id = NEW.id
      AND revision.version = NEW.current_version
      AND advance.purchase_invoice_id IS NOT NULL AND advance.invoice_reduction_irr IS NOT NULL;
    RETURN NULL;
END;
$$;
