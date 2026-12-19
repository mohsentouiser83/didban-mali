-- Allocate late purchase cost through FIFO across actual branches and preserve linked journal evidence.
CREATE OR REPLACE FUNCTION didban_purchase_cost_route(
    company uuid, root uuid, day date, amount numeric, pending_quantity numeric, pending_value numeric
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
                   - CASE WHEN layer.id = root THEN pending_quantity ELSE 0 END AS on_hand,
               layer.value_irr + coalesce(correction.capitalized, 0) AS prior_cost,
               layer.value_irr + coalesce(correction.capitalized, 0) - coalesce(usage.value, 0)
                   - CASE WHEN layer.id = root THEN pending_value ELSE 0 END AS on_hand_cost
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
        AND adjustment.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat', 'purchase_return_vat_cost', 'purchase_linked_cost')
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

CREATE OR REPLACE FUNCTION didban_sales_return_cost(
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
            AND adjustment.source_kind IN ('purchase_advance_application', 'purchase_nonrecoverable_vat', 'purchase_return_vat_cost', 'purchase_linked_cost')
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

CREATE FUNCTION didban_guard_linked_purchase_cost_effect() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.adjustment_kind <> 'price_correction' OR NOT EXISTS (
        SELECT 1 FROM journals AS journal
        JOIN journal_versions AS revision ON revision.company_id = journal.company_id
            AND revision.journal_id = journal.id AND revision.version = journal.current_version
        JOIN inventory_cost_layers AS layer ON layer.company_id = NEW.company_id AND layer.id = NEW.layer_id
        CROSS JOIN LATERAL didban_purchase_cost_effect_rows(revision.operation->'purchase_costs') AS cost
        WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
            AND journal.posted_at = NEW.posted_at AND revision.document_date = NEW.document_date
            AND revision.branch_id IS NOT DISTINCT FROM layer.branch_id
            AND revision.operation->>'workflow' = 'linked_purchase_cost'
            AND revision.operation->>'correction_id' = NEW.source_document_id::text
            AND cost.layer_id = NEW.layer_id AND cost.amount = NEW.amount_irr
            AND cost.remaining = NEW.remaining_share_irr
            AND cost.basis IS NOT DISTINCT FROM NEW.capitalized_quantity
    ) THEN RAISE EXCEPTION 'linked purchase cost must match approved branch evidence' USING ERRCODE = 'check_violation'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER inventory_linked_purchase_cost_guard BEFORE INSERT ON inventory_layer_adjustments
FOR EACH ROW WHEN (NEW.source_kind = 'purchase_linked_cost') EXECUTE FUNCTION didban_guard_linked_purchase_cost_effect();

CREATE FUNCTION didban_require_linked_purchase_cost() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb; member_count integer; amount numeric;
BEGIN
    SELECT operation INTO op FROM journal_versions WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version;
    IF op->>'workflow' IS DISTINCT FROM 'linked_purchase_cost' THEN RETURN NULL; END IF;
    SELECT count(*), coalesce(sum(adjustment.amount_irr),0) INTO member_count, amount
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
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER journals_require_linked_purchase_cost AFTER UPDATE ON journals
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
EXECUTE FUNCTION didban_require_linked_purchase_cost();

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
        WHERE adjustment.company_id = NEW.company_id AND adjustment.source_kind = 'purchase_linked_cost'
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

