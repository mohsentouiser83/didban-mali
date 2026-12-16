CREATE FUNCTION didban_purchase_vat_line_capitalized(vat jsonb, line_id uuid) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
    SELECT coalesce(vat ->> 'capitalized' = 'true'
        AND (NOT (vat ? 'nonrecoverable_line_ids') OR (vat -> 'nonrecoverable_line_ids') ? line_id::text), false);
$$;

CREATE FUNCTION didban_purchase_vat_capitalized_total(vat jsonb) RETURNS numeric
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN vat ->> 'capitalized' = 'true'
        THEN coalesce((vat ->> 'nonrecoverable_irr')::numeric, (vat ->> 'total_irr')::numeric)
        ELSE 0 END;
$$;

CREATE OR REPLACE FUNCTION didban_require_invoice_vat(
    company uuid, journal_id uuid, version integer, invoice_id uuid, direction text
) RETURNS numeric LANGUAGE plpgsql AS $$
DECLARE
    reviewed journal_versions%ROWTYPE;
    vat jsonb;
    total numeric;
    capitalized numeric;
    control numeric;
    selected integer;
    selected_tax numeric;
    ledger_tax numeric;
    reported_tax numeric;
    matched integer;
    source_count integer;
    vat_side text := CASE direction WHEN 'purchase' THEN 'debit' ELSE 'credit' END;
    vat_role text := CASE direction WHEN 'purchase' THEN 'input_vat' ELSE 'output_vat' END;
BEGIN
    SELECT revision.* INTO STRICT reviewed FROM journal_versions AS revision
    WHERE revision.company_id = company AND revision.journal_id = didban_require_invoice_vat.journal_id
      AND revision.version = didban_require_invoice_vat.version;
    vat := reviewed.operation -> 'vat';
    IF vat IS NULL THEN
        RETURN 0;
    END IF;
    total := (vat ->> 'total_irr')::numeric;
    capitalized := didban_purchase_vat_capitalized_total(vat);
    control := total - capitalized;
    SELECT count(*) INTO source_count FROM trade_document_lines AS line
    WHERE line.company_id = company AND line.document_id = invoice_id;

    SELECT count(DISTINCT amount.invoice_line_id), sum(amount.amount_irr)
    INTO matched, reported_tax
    FROM jsonb_to_recordset(vat -> 'lines') AS amount(
        invoice_line_id uuid, rule_id uuid, rule_version integer, rate_percent numeric,
        treatment text, basis_irr numeric, amount_irr numeric
    )
    JOIN trade_document_lines AS line ON line.company_id = company AND line.id = amount.invoice_line_id
      AND line.document_id = invoice_id
    JOIN trade_order_lines AS ordered ON ordered.company_id = line.company_id AND ordered.id = line.order_line_id
    JOIN vat_rule_versions AS rule ON rule.company_id = line.company_id AND rule.id = amount.rule_id
      AND rule.item_id = ordered.item_id AND rule.version = amount.rule_version
      AND rule.direction = didban_require_invoice_vat.direction
      AND rule.rate_percent = amount.rate_percent AND rule.treatment = amount.treatment
      AND reviewed.document_date BETWEEN rule.effective_from AND rule.effective_through
    JOIN vat_rule_approvals AS approval ON approval.company_id = rule.company_id AND approval.rule_id = rule.id
    WHERE amount.amount_irr * 100 = amount.basis_irr * rule.rate_percent
      AND amount.amount_irr >= 0 AND scale(amount.amount_irr) = 0
      AND EXISTS (
          SELECT 1 FROM jsonb_array_elements(reviewed.operation -> 'lines') AS net
          WHERE net ->> 'invoice_line_id' = line.id::text
            AND (net ->> 'net_irr')::numeric = amount.basis_irr
      );
    IF matched <> source_count OR matched <> jsonb_array_length(vat -> 'lines')
       OR total IS DISTINCT FROM reported_tax OR reviewed.operation ->> 'no_vat_confirmed' <> 'false'
       OR (vat ->> 'capitalized' = 'true' AND (direction <> 'purchase' OR capitalized <= 0))
       OR control < 0 OR (direction = 'purchase' AND control > 0
                          AND vat ->> 'recoverable' IS DISTINCT FROM 'true')
       OR (capitalized > 0 AND control = 0 AND (
            vat ->> 'account_id' IS NOT NULL OR vat ->> 'account_role_version' IS NOT NULL
       ))
       OR (vat ? 'nonrecoverable_irr') <> (vat ? 'nonrecoverable_line_ids')
    THEN
        RAISE EXCEPTION 'a commercial VAT effect requires approved rules and exact net line evidence'
            USING ERRCODE = 'check_violation';
    END IF;
    IF vat ? 'nonrecoverable_line_ids' THEN
        IF jsonb_typeof(vat -> 'nonrecoverable_line_ids') IS DISTINCT FROM 'array' OR capitalized <= 0
            OR (vat ->> 'nonrecoverable_irr')::numeric IS DISTINCT FROM capitalized
        THEN
            RAISE EXCEPTION 'purchase VAT requires the reviewed nonrecoverable lines' USING ERRCODE = 'check_violation';
        END IF;
        SELECT count(*), sum(tax.amount_irr) INTO selected, selected_tax
        FROM jsonb_to_recordset(vat -> 'lines') AS tax(invoice_line_id uuid, amount_irr numeric)
        WHERE tax.amount_irr > 0 AND didban_purchase_vat_line_capitalized(vat, tax.invoice_line_id);
        IF selected <> jsonb_array_length(vat -> 'nonrecoverable_line_ids')
           OR selected_tax IS DISTINCT FROM capitalized THEN
            RAISE EXCEPTION 'purchase VAT must reconcile the selected tax lines' USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF control > 0 THEN
        SELECT sum(line.amount_irr) INTO ledger_tax
        FROM journal_lines AS line JOIN chart_account_roles AS mapped
          ON mapped.company_id = line.company_id AND mapped.account_id = line.account_id
            AND mapped.role = vat_role
          AND mapped.version = (vat ->> 'account_role_version')::integer
        WHERE line.company_id = company AND line.journal_id = didban_require_invoice_vat.journal_id
          AND line.version = didban_require_invoice_vat.version AND NOT line.is_replacement
          AND line.side = vat_side AND line.account_id::text = vat ->> 'account_id';
        IF control IS DISTINCT FROM ledger_tax THEN
            RAISE EXCEPTION 'the VAT control account must match the approved invoice amount'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN total;
END;
$$;

CREATE OR REPLACE FUNCTION didban_require_purchase_vat_cost_effects() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    approved jsonb;
    actual numeric;
    covered integer;
BEGIN
    SELECT operation INTO approved FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    IF approved #>> '{vat,capitalized}' IS DISTINCT FROM 'true' THEN
        RETURN NULL;
    END IF;
    PERFORM didban_require_purchase_cost_effects(
        NEW.company_id, NEW.id, 'purchase_nonrecoverable_vat', approved -> 'purchase_costs'
    );
    IF EXISTS (
        SELECT 1 FROM purchase_invoice_allocations AS matched
        WHERE matched.company_id = NEW.company_id AND matched.invoice_id = NEW.purchase_invoice_id
        GROUP BY matched.receipt_line_id
        HAVING bool_or(didban_purchase_vat_line_capitalized(approved -> 'vat', matched.invoice_line_id))
           AND NOT bool_and(didban_purchase_vat_line_capitalized(approved -> 'vat', matched.invoice_line_id))
    ) THEN
        RAISE EXCEPTION 'each VAT treatment requires traceable receipt costs' USING ERRCODE = 'check_violation';
    END IF;
    WITH basis AS (
        SELECT matched.receipt_line_id, matched.cleared_irr, tax.amount_irr, tax.basis_irr,
               sum(matched.cleared_irr) OVER (
                   PARTITION BY matched.invoice_line_id ORDER BY matched.receipt_line_id
               ) AS cumulative
        FROM purchase_invoice_allocations AS matched
        JOIN jsonb_to_recordset(approved #> '{vat,lines}') AS tax(
            invoice_line_id uuid, amount_irr numeric, basis_irr numeric
        ) ON tax.invoice_line_id = matched.invoice_line_id AND tax.amount_irr > 0
        WHERE matched.company_id = NEW.company_id AND matched.invoice_id = NEW.purchase_invoice_id
          AND didban_purchase_vat_line_capitalized(approved -> 'vat', matched.invoice_line_id)
    ), allocated AS (
        SELECT receipt_line_id,
            sum(didban_purchase_cost_round(amount_irr * cumulative, basis_irr) -
                didban_purchase_cost_round(amount_irr * (cumulative - cleared_irr), basis_irr)) AS amount
        FROM basis GROUP BY receipt_line_id
    )
    SELECT sum(allocated.amount), count(*) FILTER (WHERE allocated.amount > 0)
    INTO actual, covered FROM allocated
    WHERE allocated.amount = 0 OR EXISTS (
        SELECT 1 FROM jsonb_to_recordset(approved -> 'purchase_costs') AS cost(
            receipt_line_id uuid, amount_irr numeric
        )
        WHERE cost.receipt_line_id = allocated.receipt_line_id AND cost.amount_irr = allocated.amount
    );
    IF actual IS DISTINCT FROM didban_purchase_vat_capitalized_total(approved -> 'vat')
        OR covered <> jsonb_array_length(approved -> 'purchase_costs') THEN
        RAISE EXCEPTION 'capitalized purchase VAT must match the tax on the billed receipts'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION didban_returned_capitalized_vat(
    company uuid, source_journal uuid, invoice_line uuid, receipt uuid,
    quantity numeric, earlier numeric, returned_now numeric
) RETURNS numeric LANGUAGE sql STABLE AS $$
    WITH portions AS (
        SELECT matched.receipt_line_id, matched.cleared_irr, tax.amount_irr, tax.basis_irr,
               sum(matched.cleared_irr) OVER (ORDER BY matched.receipt_line_id) AS cumulative
        FROM journals AS journal
        JOIN journal_versions AS revision ON revision.company_id = journal.company_id
            AND revision.journal_id = journal.id AND revision.version = journal.current_version
        JOIN purchase_invoice_allocations AS matched ON matched.company_id = journal.company_id
            AND matched.invoice_id = journal.purchase_invoice_id AND matched.invoice_line_id = invoice_line
        JOIN jsonb_to_recordset(revision.operation #> '{vat,lines}') AS tax(
            invoice_line_id uuid, amount_irr numeric, basis_irr numeric
        ) ON tax.invoice_line_id = matched.invoice_line_id AND tax.amount_irr > 0
        WHERE journal.company_id = company AND journal.id = source_journal
            AND journal.posted_at IS NOT NULL
            AND didban_purchase_vat_line_capitalized(revision.operation -> 'vat', invoice_line)
    ), billed_tax AS (
        SELECT didban_purchase_cost_round(amount_irr * cumulative, basis_irr) -
               didban_purchase_cost_round(amount_irr * (cumulative - cleared_irr), basis_irr) AS amount
        FROM portions WHERE receipt_line_id = receipt
    )
    SELECT coalesce((
        SELECT didban_purchase_cost_round(amount * (earlier + returned_now), quantity) -
               didban_purchase_cost_round(amount * earlier, quantity) FROM billed_tax
    ), 0);
$$;

CREATE OR REPLACE FUNCTION didban_require_return_vat(
    company uuid, source_journal uuid, return_journal uuid, invoice_line uuid,
    returned_now numeric, purchase boolean
) RETURNS numeric LANGUAGE plpgsql AS $$
DECLARE
    tax numeric := didban_returned_vat(company, source_journal, invoice_line, returned_now, purchase);
    vat_account uuid;
    capitalized boolean;
    posted_tax numeric;
BEGIN
    IF tax = 0 THEN
        RETURN tax;
    END IF;
    SELECT (revision.operation #>> '{vat,account_id}')::uuid,
        didban_purchase_vat_line_capitalized(revision.operation -> 'vat', invoice_line)
    INTO vat_account, capitalized
    FROM journals AS journal JOIN journal_versions AS revision ON revision.company_id = journal.company_id
      AND revision.journal_id = journal.id AND revision.version = journal.current_version
    WHERE journal.company_id = company AND journal.id = source_journal;
    IF purchase AND capitalized THEN
        RETURN 0;
    END IF;
    SELECT sum(line.amount_irr) INTO posted_tax FROM journals AS journal
    JOIN journal_lines AS line ON line.company_id = journal.company_id AND line.journal_id = journal.id
      AND line.version = journal.current_version AND NOT line.is_replacement
    WHERE journal.company_id = company AND journal.id = return_journal AND journal.posted_at IS NOT NULL
      AND line.account_id = vat_account AND line.side = CASE WHEN purchase THEN 'credit' ELSE 'debit' END;
    IF posted_tax IS DISTINCT FROM tax THEN
        RAISE EXCEPTION 'the return journal must reverse the VAT on its original control account'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN tax;
END;
$$;
