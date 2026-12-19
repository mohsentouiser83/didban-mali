-- Preserve the exact late freight allocation to returned goods and remaining FIFO.
CREATE OR REPLACE FUNCTION didban_require_linked_purchase_cost() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE op jsonb; amount numeric; expected_entries jsonb; received numeric; returned numeric; returned_amount numeric := 0;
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
    IF op->>'returned_freight' = 'true' THEN
        SELECT quantity INTO STRICT received FROM purchase_receipt_layers WHERE company_id = NEW.company_id
            AND receipt_line_id::text = op->>'receipt_line_id';
        SELECT coalesce(sum(posting.quantity),0) INTO returned FROM purchase_return_postings AS posting
        JOIN trade_returns AS returned_doc ON returned_doc.company_id = posting.company_id AND returned_doc.id = posting.return_id
        WHERE posting.company_id = NEW.company_id AND posting.receipt_line_id::text = op->>'receipt_line_id'
            AND returned_doc.document_date <= (op->>'document_date')::date;
        returned_amount := didban_purchase_cost_round((op->>'amount_irr')::numeric * returned, received);
        IF returned_amount IS DISTINCT FROM (op->>'returned_share_irr')::numeric
            OR returned IS DISTINCT FROM (op->>'returned_quantity')::numeric
            OR returned_amount < 0 OR (op->>'returned_claim_irr')::numeric NOT BETWEEN 0 AND returned_amount
            OR (returned_amount > 0 AND coalesce(length(trim(op->>'returned_evidence')),0) = 0)
        THEN RAISE EXCEPTION 'returned freight requires exact reviewed allocation' USING ERRCODE = 'check_violation'; END IF;
    END IF;
    IF amount + returned_amount <> (op->>'amount_irr')::numeric OR (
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

