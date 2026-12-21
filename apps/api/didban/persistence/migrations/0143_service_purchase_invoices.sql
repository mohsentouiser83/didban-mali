ALTER TABLE master_data_records ADD COLUMN is_service boolean NOT NULL DEFAULT false
    CHECK (NOT is_service OR kind = 'item');
ALTER TABLE trade_orders ADD COLUMN is_service boolean NOT NULL DEFAULT false
    CHECK (NOT is_service OR kind = 'purchase');
ALTER TABLE trade_documents ALTER COLUMN warehouse_id DROP NOT NULL;
ALTER TABLE trade_document_lines ALTER COLUMN warehouse_id DROP NOT NULL;
ALTER TABLE trade_document_lines ADD COLUMN service_account_id uuid;
ALTER TABLE trade_document_lines ADD CONSTRAINT trade_service_account_fk
    FOREIGN KEY (company_id, service_account_id) REFERENCES chart_accounts (company_id, id);
ALTER TABLE trade_document_lines ADD CONSTRAINT trade_service_document_fk
    FOREIGN KEY (company_id, document_id, order_id) REFERENCES trade_documents (company_id, id, order_id);

CREATE FUNCTION didban_guard_service_order_line() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_orders ordered JOIN master_data_records item
            ON item.company_id = ordered.company_id AND item.id = NEW.item_id
        WHERE ordered.company_id = NEW.company_id AND ordered.id = NEW.order_id
            AND item.is_service = ordered.is_service
    ) THEN
        RAISE EXCEPTION 'service and stock order lines must be separate' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trade_order_lines_service_guard BEFORE INSERT OR UPDATE ON trade_order_lines
    FOR EACH ROW EXECUTE FUNCTION didban_guard_service_order_line();

CREATE FUNCTION didban_guard_service_document() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_orders ordered WHERE ordered.company_id = NEW.company_id
            AND ordered.id = NEW.order_id AND ordered.is_service = (NEW.warehouse_id IS NULL)
            AND (NOT ordered.is_service OR (NEW.document_type = 'invoice'
                AND NEW.branch_id IS NOT DISTINCT FROM ordered.branch_id))
    ) THEN
        RAISE EXCEPTION 'a service purchase has an invoice without warehouse movement' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trade_documents_service_guard BEFORE INSERT OR UPDATE ON trade_documents
    FOR EACH ROW EXECUTE FUNCTION didban_guard_service_document();

CREATE FUNCTION didban_guard_service_document_line() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_documents doc WHERE doc.company_id = NEW.company_id
            AND doc.id = NEW.document_id AND doc.order_id = NEW.order_id
            AND doc.document_type = NEW.document_type
            AND doc.warehouse_id IS NOT DISTINCT FROM NEW.warehouse_id
            AND (NEW.service_account_id IS NOT NULL) = (doc.warehouse_id IS NULL)
            AND (doc.warehouse_id IS NOT NULL OR NEW.lot_id IS NULL)
    ) THEN
        RAISE EXCEPTION 'service invoice line requires an account and no stock location' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER trade_document_lines_service_guard BEFORE INSERT OR UPDATE ON trade_document_lines
    FOR EACH ROW EXECUTE FUNCTION didban_guard_service_document_line();

CREATE OR REPLACE FUNCTION didban_require_purchase_invoice_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    payable_amount numeric;
    vat_amount numeric;
BEGIN
    IF NEW.purchase_invoice_id IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT amount_irr INTO payable_amount FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.purchase_invoice_id AND journal_id = NEW.id;

    vat_amount := didban_require_invoice_vat(
        NEW.company_id, NEW.id, NEW.current_version, NEW.purchase_invoice_id, 'purchase'
    );
    IF EXISTS (SELECT 1 FROM trade_documents WHERE company_id = NEW.company_id
        AND id = NEW.purchase_invoice_id AND warehouse_id IS NULL) THEN
        IF EXISTS (
            WITH approved AS (
                SELECT operation FROM journal_versions WHERE company_id = NEW.company_id
                    AND journal_id = NEW.id AND version = NEW.current_version
            ), expected AS (
                SELECT source.service_account_id AS account_id,
                    sum(source.quantity * source.unit_price_irr + coalesce((
                        SELECT (tax ->> 'amount_irr')::numeric
                        FROM jsonb_array_elements(approved.operation #> '{vat,lines}') tax
                        WHERE tax ->> 'invoice_line_id' = source.id::text
                          AND didban_purchase_vat_line_capitalized(approved.operation -> 'vat', source.id)
                    ), 0)) AS amount
                FROM trade_document_lines source CROSS JOIN approved
                WHERE source.company_id = NEW.company_id AND source.document_id = NEW.purchase_invoice_id
                GROUP BY source.service_account_id
            )
            SELECT 1 FROM expected WHERE amount IS DISTINCT FROM (
                SELECT sum(ledger.amount_irr) FROM journal_lines ledger
                WHERE ledger.company_id = NEW.company_id AND ledger.journal_id = NEW.id
                    AND ledger.version = NEW.current_version AND ledger.side = 'debit'
                    AND ledger.account_id = expected.account_id AND NOT ledger.is_replacement
            )
        ) THEN
            RAISE EXCEPTION 'service invoice debit must equal the reviewed service cost' USING ERRCODE = '23514';
        END IF;
        IF payable_amount IS NULL OR payable_amount - vat_amount IS DISTINCT FROM (
            SELECT sum(quantity * unit_price_irr) FROM trade_document_lines
            WHERE company_id = NEW.company_id AND document_id = NEW.purchase_invoice_id
        ) OR payable_amount IS DISTINCT FROM (
            SELECT sum(amount_irr) FROM journal_lines WHERE company_id = NEW.company_id
                AND journal_id = NEW.id AND version = NEW.current_version AND side = 'credit'
                AND NOT is_replacement
        ) OR EXISTS (SELECT 1 FROM purchase_invoice_allocations WHERE company_id = NEW.company_id
            AND invoice_id = NEW.purchase_invoice_id) OR EXISTS (
            SELECT 1 FROM trade_document_lines source
            WHERE source.company_id = NEW.company_id AND source.document_id = NEW.purchase_invoice_id
                AND NOT EXISTS (SELECT 1 FROM journal_lines ledger WHERE ledger.company_id = NEW.company_id
                    AND ledger.journal_id = NEW.id AND ledger.version = NEW.current_version
                    AND ledger.account_id = source.service_account_id AND ledger.side = 'debit')
        ) THEN
            RAISE EXCEPTION 'a service invoice requires exact payable and service expenses or assets'
                USING ERRCODE = '23514';
        END IF;
        RETURN NULL;
    END IF;
    IF payable_amount IS NULL OR payable_amount - vat_amount IS DISTINCT FROM (
        SELECT sum(cleared_irr) FROM purchase_invoice_allocations
        WHERE company_id = NEW.company_id AND invoice_id = NEW.purchase_invoice_id
    ) OR payable_amount IS DISTINCT FROM (
        SELECT sum(amount_irr) FROM journal_lines
        WHERE company_id = NEW.company_id AND journal_id = NEW.id
          AND version = NEW.current_version AND side = 'credit' AND NOT is_replacement
    ) OR EXISTS (
        SELECT 1 FROM trade_document_lines AS line
        LEFT JOIN purchase_invoice_allocations AS allocation
          ON allocation.company_id = line.company_id AND allocation.invoice_line_id = line.id
        WHERE line.company_id = NEW.company_id AND line.document_id = NEW.purchase_invoice_id
        GROUP BY line.id, line.quantity
        HAVING sum(allocation.quantity) IS DISTINCT FROM line.quantity
    ) OR EXISTS (
        SELECT 1 FROM purchase_invoice_allocations AS allocation
        JOIN trade_document_matches AS match
          ON match.company_id = allocation.company_id
         AND match.invoice_line_id = allocation.invoice_line_id
         AND match.movement_line_id = allocation.receipt_line_id
        WHERE allocation.company_id = NEW.company_id AND allocation.invoice_id = NEW.purchase_invoice_id
          AND allocation.quantity IS DISTINCT FROM match.quantity
    ) THEN
        RAISE EXCEPTION 'a posted purchase invoice requires its payable and receipt allocations'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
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
    IF EXISTS (SELECT 1 FROM trade_documents WHERE company_id = NEW.company_id
        AND id = NEW.purchase_invoice_id AND warehouse_id IS NULL) THEN
        RETURN NULL;
    END IF;
    PERFORM didban_require_purchase_cost_effects(
        NEW.company_id, NEW.id, 'purchase_nonrecoverable_vat', approved -> 'purchase_costs'
    );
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

CREATE OR REPLACE FUNCTION didban_guard_purchase_vat_journal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    approved jsonb;
    day date;
BEGIN
    SELECT operation, document_date INTO approved, day
    FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    IF EXISTS (SELECT 1 FROM trade_documents WHERE company_id = NEW.company_id
        AND id = NEW.purchase_invoice_id AND warehouse_id IS NULL) THEN
        RETURN NEW;
    END IF;
    IF approved #>> '{vat,capitalized}' = 'true' THEN
        PERFORM didban_verify_purchase_cost_lines(
            NEW.company_id, NEW.id, NEW.current_version, day, approved -> 'purchase_costs'
        );
    END IF;
    RETURN NEW;
END;
$$;
