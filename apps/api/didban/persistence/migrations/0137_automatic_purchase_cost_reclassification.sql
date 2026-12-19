-- All linked reclassifications post with their exact reviewed invoice or advance version.
CREATE FUNCTION didban_require_purchase_cost_reclassifications() RETURNS trigger LANGUAGE plpgsql AS $$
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
            OR (op->>'source_kind' = 'advance_application' AND parent.advance_application_id = parent_source_id));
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
                          AND revision.operation->>'source_kind' = 'advance_application')))
            THEN RAISE EXCEPTION 'purchase cost requires the reviewed linked reclassification journals' USING ERRCODE = 'check_violation'; END IF;
        END LOOP;
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER journals_require_purchase_cost_reclassifications AFTER UPDATE ON journals
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
EXECUTE FUNCTION didban_require_purchase_cost_reclassifications();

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


CREATE OR REPLACE FUNCTION didban_require_branch_transfer_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    op jsonb;
    stage text;
    move_count integer;
    debit_total numeric;
    credit_total numeric;
    closed_quantity numeric;
    closed_value numeric;
    corrected_value numeric;
BEGIN
    SELECT operation INTO op FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    IF op->>'workflow' IS DISTINCT FROM 'inventory_branch_transfer' THEN RETURN NULL; END IF;
    stage := op->>'stage';
    SELECT count(*) INTO move_count FROM inventory_movements WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND source_kind = 'branch_transfer_' || stage;
    SELECT coalesce(sum(amount_irr) FILTER (WHERE side = 'debit'), 0),
           coalesce(sum(amount_irr) FILTER (WHERE side = 'credit'), 0)
        INTO debit_total, credit_total FROM journal_lines WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version AND NOT is_replacement;
    IF stage NOT IN ('dispatch', 'receipt', 'loss') OR move_count <> (CASE WHEN stage = 'loss' THEN 1 ELSE 2 END)
       OR debit_total <= 0 OR debit_total <> credit_total OR debit_total <> (op->>'value_irr')::numeric
       OR (stage <> 'loss' AND NOT EXISTS (SELECT 1 FROM inventory_movements AS inbound JOIN inventory_movements AS outbound
            ON outbound.company_id = inbound.company_id AND outbound.id = inbound.counterpart_movement_id
            WHERE inbound.company_id = NEW.company_id AND inbound.journal_id = NEW.id AND outbound.journal_id = NEW.id
                AND inbound.source_kind = 'branch_transfer_' || stage AND outbound.source_kind = inbound.source_kind))
       OR (stage IN ('receipt', 'loss') AND NOT EXISTS (SELECT 1 FROM journals AS dispatch JOIN journal_versions AS revision
            ON revision.company_id = dispatch.company_id AND revision.journal_id = dispatch.id AND revision.version = dispatch.current_version
            WHERE dispatch.company_id = NEW.company_id AND dispatch.id = (op->>'dispatch_journal_id')::uuid
                AND dispatch.posted_at IS NOT NULL AND revision.digest = op->>'dispatch_digest'
                AND revision.operation->>'workflow' = 'inventory_branch_transfer'
                AND revision.operation->>'stage' = 'dispatch'
                AND revision.operation->>'transfer_id' = op->>'transfer_id'
                AND revision.operation->>'quantity' = op->>'dispatched_quantity'
                AND revision.operation->>'value_irr' = op->>'dispatch_value_irr'))
       OR (stage = 'loss' AND (coalesce(length(trim(op->>'reason')),0) = 0 OR NOT EXISTS (
           SELECT 1 FROM journal_lines WHERE company_id = NEW.company_id AND journal_id = NEW.id
               AND version = NEW.current_version AND side = 'debit' AND account_id::text = op->>'expense_account_id'
               AND amount_irr = debit_total)))
    THEN
        RAISE EXCEPTION 'posted branch transfer must include both matching stock movements and their value' USING ERRCODE = 'check_violation';
    END IF;
    IF stage IN ('receipt','loss') THEN
        SELECT coalesce(sum((revision.operation->>'quantity')::numeric),0),
               coalesce(sum((revision.operation->>'value_irr')::numeric),0)
        INTO closed_quantity, closed_value FROM journals AS journal
        JOIN journal_versions AS revision ON revision.company_id = journal.company_id
            AND revision.journal_id = journal.id AND revision.version = journal.current_version
        WHERE journal.company_id = NEW.company_id AND journal.posted_at IS NOT NULL
            AND revision.operation->>'workflow' = 'inventory_branch_transfer'
            AND revision.operation->>'transfer_id' = op->>'transfer_id'
            AND revision.operation->>'stage' IN ('receipt','loss');
        SELECT coalesce(sum(adjustment.remaining_share_irr),0) INTO corrected_value
        FROM inventory_layer_adjustments AS adjustment JOIN inventory_cost_layers AS layer
            ON layer.company_id = adjustment.company_id AND layer.id = adjustment.layer_id
        JOIN inventory_movements AS move ON move.company_id = layer.company_id AND move.id = layer.movement_id
        WHERE adjustment.company_id = NEW.company_id AND adjustment.source_kind IN ('purchase_linked_cost', 'purchase_advance_application', 'purchase_nonrecoverable_vat', 'purchase_return_vat_cost')
            AND move.source_kind = 'branch_transfer_dispatch' AND move.direction = 'in'
            AND move.source_document_id::text = op->>'transfer_id';
        IF closed_quantity > (op->>'dispatched_quantity')::numeric OR closed_value > (op->>'dispatch_value_irr')::numeric + corrected_value
            OR (stage = 'loss' AND (closed_quantity <> (op->>'dispatched_quantity')::numeric
                OR closed_value <> (op->>'dispatch_value_irr')::numeric + corrected_value)) THEN
            RAISE EXCEPTION 'branch receipt and loss must reconcile to dispatched stock' USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NULL;
END;
$$;

