-- Seal all branch journal entries and retain transit receipt debit evidence for ordinary cost routes.
CREATE OR REPLACE FUNCTION didban_guard_linked_purchase_cost_effect() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.adjustment_kind <> 'price_correction' OR NOT EXISTS (
        SELECT 1 FROM journals AS journal
        JOIN journal_versions AS revision ON revision.company_id = journal.company_id
            AND revision.journal_id = journal.id AND revision.version = journal.current_version
        JOIN inventory_cost_layers AS layer ON layer.company_id = NEW.company_id AND layer.id = NEW.layer_id
        JOIN inventory_cost_layers AS root ON root.company_id = layer.company_id
            AND root.id = coalesce(layer.fifo_root_layer_id, layer.id)
        JOIN inventory_movements AS original ON original.company_id = root.company_id AND original.id = root.movement_id
        CROSS JOIN LATERAL didban_purchase_cost_effect_rows(revision.operation->'purchase_costs') AS cost
        WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
            AND journal.posted_at = NEW.posted_at AND revision.document_date = NEW.document_date
            AND revision.branch_id IS NOT DISTINCT FROM layer.branch_id
            AND revision.operation->>'workflow' = 'linked_purchase_cost'
            AND revision.operation->>'correction_id' = NEW.source_document_id::text
            AND original.source_kind = 'purchase_receipt'
            AND original.source_line_id::text = revision.operation->>'receipt_line_id'
            AND cost.layer_id = NEW.layer_id AND cost.amount = NEW.amount_irr
            AND cost.remaining = NEW.remaining_share_irr
            AND cost.basis IS NOT DISTINCT FROM NEW.capitalized_quantity
    ) THEN RAISE EXCEPTION 'linked purchase cost must match approved branch evidence' USING ERRCODE = 'check_violation'; END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION didban_require_linked_purchase_cost() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb; amount numeric; expected_entries jsonb;
BEGIN
    SELECT operation INTO op FROM journal_versions WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version;
    IF op->>'workflow' IS DISTINCT FROM 'linked_purchase_cost' THEN RETURN NULL; END IF;
    SELECT coalesce(sum(adjustment.amount_irr),0) INTO amount
    FROM journals AS journal JOIN journal_versions AS revision ON revision.company_id = journal.company_id
        AND revision.journal_id = journal.id AND revision.version = journal.current_version
    LEFT JOIN inventory_layer_adjustments AS adjustment ON adjustment.company_id = journal.company_id
        AND adjustment.journal_id = journal.id AND adjustment.source_kind = 'purchase_linked_cost'
    WHERE journal.company_id = NEW.company_id AND journal.posted_at IS NOT NULL
        AND revision.operation->>'workflow' = 'linked_purchase_cost'
        AND revision.operation->>'correction_id' = op->>'correction_id'
        AND revision.operation->>'plan_digest' = op->>'plan_digest';
    IF amount <> (op->>'amount_irr')::numeric OR (
        SELECT count(*) FROM journals AS journal JOIN journal_versions AS revision
            ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
            AND revision.version = journal.current_version
        WHERE journal.company_id = NEW.company_id AND journal.posted_at IS NOT NULL
            AND revision.operation->>'workflow' = 'linked_purchase_cost'
            AND revision.operation->>'correction_id' = op->>'correction_id'
            AND revision.operation->>'plan_digest' = op->>'plan_digest'
    ) <> jsonb_array_length(op->'members') THEN
        RAISE EXCEPTION 'linked purchase cost requires every approved branch journal and its exact effects'
            USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (SELECT 1 FROM didban_purchase_cost_effect_rows(op->'purchase_costs') AS cost
        WHERE NOT EXISTS (SELECT 1 FROM inventory_layer_adjustments AS adjustment
            WHERE adjustment.company_id = NEW.company_id AND adjustment.journal_id = NEW.id
                AND adjustment.layer_id = cost.layer_id AND adjustment.amount_irr = cost.amount
                AND adjustment.remaining_share_irr = cost.remaining AND adjustment.source_kind = 'purchase_linked_cost'))
    THEN RAISE EXCEPTION 'linked purchase cost has missing stock effects' USING ERRCODE = 'check_violation'; END IF;
    PERFORM didban_require_purchase_cost_effects(NEW.company_id, NEW.id, 'purchase_linked_cost', op->'purchase_costs');
    SELECT member->'entries' INTO expected_entries FROM jsonb_array_elements(op->'members') AS member
    WHERE member->>'branch_id' IS NOT DISTINCT FROM op->>'member_branch_id';
    IF expected_entries IS NULL OR EXISTS (
        (SELECT account_id, side, amount_irr, detail1_id, detail2_id, project_id, cost_center_id, sales_channel_id
         FROM jsonb_to_recordset(expected_entries) AS entry(account_id uuid, side text, amount_irr numeric,
             detail1_id uuid, detail2_id uuid, project_id uuid, cost_center_id uuid, sales_channel_id uuid)
         EXCEPT ALL
         SELECT line.account_id, line.side::text, line.amount_irr, line.detail1_id, line.detail2_id,
             line.project_id, line.cost_center_id, line.sales_channel_id
         FROM journal_lines AS line WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
             AND line.version = NEW.current_version AND NOT line.is_replacement)
        UNION ALL
        (SELECT line.account_id, line.side::text, line.amount_irr, line.detail1_id, line.detail2_id,
             line.project_id, line.cost_center_id, line.sales_channel_id
         FROM journal_lines AS line WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
             AND line.version = NEW.current_version AND NOT line.is_replacement
         EXCEPT ALL
         SELECT account_id, side, amount_irr, detail1_id, detail2_id, project_id, cost_center_id, sales_channel_id
         FROM jsonb_to_recordset(expected_entries) AS entry(account_id uuid, side text, amount_irr numeric,
             detail1_id uuid, detail2_id uuid, project_id uuid, cost_center_id uuid, sales_channel_id uuid))
    ) THEN RAISE EXCEPTION 'linked purchase cost journal must match all reviewed ledger entries' USING ERRCODE = 'check_violation'; END IF;
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION didban_verify_purchase_cost_lines(
    company uuid, journal_id uuid, revision integer, day date, costs jsonb,
    pending_quantity numeric, pending_value numeric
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
            company, cost.layer_id, day, cost.amount_irr, pending_quantity, pending_value
        );
        IF current_route IS NULL OR (cost.route IS NOT NULL AND cost.route <> current_route)
            OR (cost.route IS NULL AND jsonb_array_length(current_route) <> 1)
        THEN
            RAISE EXCEPTION 'purchase cost must reconcile its stock and expense destinations'
                USING ERRCODE = 'check_violation';
        END IF;
        expected_legs := expected_legs || jsonb_build_array(
            inventory.leg || jsonb_build_object('amount_irr', -pending_value)
        );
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
                    AND original.account_id::text = CASE WHEN move.source_kind IN ('stocktake_shortage', 'promotional_issue')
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

