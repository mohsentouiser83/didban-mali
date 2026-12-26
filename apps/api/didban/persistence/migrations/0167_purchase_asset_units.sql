-- A direct purchase fixes each line's treatment before any movement can reference it.
ALTER TABLE trade_order_lines ADD COLUMN asset_category_id uuid;
ALTER TABLE trade_order_lines ADD FOREIGN KEY (company_id, asset_category_id)
    REFERENCES fixed_asset_categories (company_id, id);
ALTER TABLE trade_order_lines ADD CHECK (asset_category_id IS NULL OR (
    quantity = trunc(quantity) AND quantity BETWEEN 1 AND 1000 AND unit_price_irr > 0
    AND quantity * unit_price_irr = trunc(quantity * unit_price_irr)
));

CREATE OR REPLACE FUNCTION didban_guard_service_document() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_orders ordered WHERE ordered.company_id = NEW.company_id
            AND ordered.id = NEW.order_id
            AND (NEW.warehouse_id IS NULL) = (ordered.is_service OR (
                ordered.kind = 'purchase' AND NOT EXISTS (
                    SELECT 1 FROM trade_order_lines line WHERE line.company_id = ordered.company_id
                      AND line.order_id = ordered.id AND line.asset_category_id IS NULL
                )
            ))
            AND (NEW.warehouse_id IS NOT NULL OR (NEW.document_type = 'invoice'
                AND NEW.branch_id IS NOT DISTINCT FROM ordered.branch_id))
    ) THEN
        RAISE EXCEPTION 'purchase document warehouse does not match the order' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION didban_guard_service_document_line() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM trade_documents doc
        JOIN trade_order_lines ordered ON ordered.company_id = doc.company_id
            AND ordered.order_id = doc.order_id AND ordered.id = NEW.order_line_id
        JOIN trade_orders source ON source.company_id = doc.company_id AND source.id = doc.order_id
        WHERE doc.company_id = NEW.company_id AND doc.id = NEW.document_id AND doc.order_id = NEW.order_id
            AND doc.document_type = NEW.document_type
            AND (NEW.service_account_id IS NOT NULL) = source.is_service
            AND (NEW.warehouse_id IS NOT NULL OR NEW.lot_id IS NULL)
            AND CASE WHEN ordered.asset_category_id IS NOT NULL THEN
                source.kind = 'purchase' AND NOT source.is_service AND NEW.document_type = 'invoice'
                AND NEW.warehouse_id IS NULL AND NEW.quantity = ordered.quantity
                AND NEW.unit_price_irr = ordered.unit_price_irr
            ELSE doc.warehouse_id IS NOT DISTINCT FROM NEW.warehouse_id END
    ) THEN
        RAISE EXCEPTION 'invalid purchase line treatment' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE UNIQUE INDEX trade_asset_invoice_once ON trade_document_lines (company_id, order_line_id)
    WHERE warehouse_id IS NULL AND service_account_id IS NULL;

CREATE TABLE fixed_asset_purchase_units (
    company_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    invoice_line_id uuid NOT NULL,
    unit_number integer NOT NULL CHECK (unit_number BETWEEN 1 AND 1000),
    source_journal_id uuid NOT NULL,
    source_version integer NOT NULL,
    cost_position integer NOT NULL CHECK (cost_position > 0),
    proposed_cost_irr numeric NOT NULL CHECK (proposed_cost_irr > 0 AND scale(proposed_cost_irr) = 0),
    PRIMARY KEY (company_id, invoice_line_id, unit_number),
    FOREIGN KEY (company_id, invoice_id, invoice_line_id)
        REFERENCES trade_document_lines (company_id, document_id, id),
    FOREIGN KEY (company_id, invoice_id) REFERENCES purchase_invoice_payables (company_id, invoice_id),
    FOREIGN KEY (company_id, invoice_id, source_journal_id)
        REFERENCES journals (company_id, purchase_invoice_id, id),
    FOREIGN KEY (company_id, source_journal_id, source_version)
        REFERENCES journal_versions (company_id, journal_id, version)
);
ALTER TABLE fixed_asset_purchase_units ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixed_asset_purchase_units FORCE ROW LEVEL SECURITY;
CREATE POLICY fixed_asset_purchase_units_company_isolation ON fixed_asset_purchase_units
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE fixed_assets ADD COLUMN purchase_line_id uuid;
ALTER TABLE fixed_assets ADD COLUMN purchase_unit integer;
ALTER TABLE fixed_assets ADD CHECK ((purchase_line_id IS NULL) = (purchase_unit IS NULL));
ALTER TABLE fixed_assets ADD UNIQUE (company_id, purchase_line_id, purchase_unit);
ALTER TABLE fixed_assets ADD FOREIGN KEY (company_id, purchase_line_id, purchase_unit)
    REFERENCES fixed_asset_purchase_units (company_id, invoice_line_id, unit_number);

CREATE FUNCTION didban_guard_asset_purchase_source() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.purchase_line_id IS NULL THEN
        IF EXISTS (SELECT 1 FROM fixed_asset_purchase_units unit WHERE unit.company_id = NEW.company_id
            AND unit.source_journal_id = NEW.source_journal_id AND unit.cost_position = NEW.cost_position) THEN
            RAISE EXCEPTION 'register the reserved asset through its invoice' USING ERRCODE = '23514';
        END IF;
    ELSIF NOT EXISTS (
        SELECT 1 FROM fixed_asset_purchase_units unit
        JOIN trade_document_lines line ON line.company_id = unit.company_id AND line.id = unit.invoice_line_id
        JOIN trade_order_lines ordered ON ordered.company_id = line.company_id AND ordered.id = line.order_line_id
        WHERE unit.company_id = NEW.company_id AND unit.invoice_line_id = NEW.purchase_line_id
            AND unit.unit_number = NEW.purchase_unit AND unit.source_journal_id = NEW.source_journal_id
            AND unit.source_version = NEW.source_version AND unit.cost_position = NEW.cost_position
            AND ordered.asset_category_id = NEW.category_id AND NEW.basis = 'acquired'
    ) THEN
        RAISE EXCEPTION 'asset source differs from the purchase unit' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER fixed_assets_purchase_source BEFORE INSERT ON fixed_assets
    FOR EACH ROW EXECUTE FUNCTION didban_guard_asset_purchase_source();

CREATE OR REPLACE FUNCTION didban_require_purchase_invoice_effects() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    payable_amount numeric;
    vat_amount numeric;
    reviewed jsonb;
BEGIN
    IF NEW.purchase_invoice_id IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT amount_irr INTO payable_amount FROM purchase_invoice_payables
    WHERE company_id = NEW.company_id AND invoice_id = NEW.purchase_invoice_id AND journal_id = NEW.id;

    vat_amount := didban_require_invoice_vat(
        NEW.company_id, NEW.id, NEW.current_version, NEW.purchase_invoice_id, 'purchase'
    );
    IF EXISTS (SELECT 1 FROM trade_document_lines WHERE company_id = NEW.company_id
        AND document_id = NEW.purchase_invoice_id AND service_account_id IS NOT NULL) THEN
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
    SELECT operation INTO reviewed FROM journal_versions WHERE company_id = NEW.company_id
        AND journal_id = NEW.id AND version = NEW.current_version;
    IF EXISTS (
        SELECT 1 FROM trade_document_lines source
        JOIN trade_order_lines ordered ON ordered.company_id = source.company_id AND ordered.id = source.order_line_id
        JOIN fixed_asset_categories category ON category.company_id = ordered.company_id
            AND category.id = ordered.asset_category_id
        LEFT JOIN journal_lines ledger ON ledger.company_id = source.company_id AND ledger.journal_id = NEW.id
            AND ledger.version = NEW.current_version AND ledger.side = 'debit' AND NOT ledger.is_replacement
            AND ledger.account_id = category.cost_account_id
            AND ledger.position = (reviewed -> 'assets' -> source.id::text ->> 'cost_position')::integer
        LEFT JOIN fixed_asset_purchase_units unit ON unit.company_id = source.company_id
            AND unit.invoice_line_id = source.id AND unit.source_version = NEW.current_version
            AND unit.cost_position = ledger.position AND unit.unit_number <= source.quantity
        WHERE source.company_id = NEW.company_id AND source.document_id = NEW.purchase_invoice_id
        GROUP BY source.id, ledger.amount_irr, category.id
        HAVING count(unit.unit_number) <> source.quantity
            OR sum(unit.proposed_cost_irr) IS DISTINCT FROM ledger.amount_irr
            OR reviewed -> 'assets' -> source.id::text ->> 'category_id' IS DISTINCT FROM category.id::text
            OR ledger.amount_irr IS DISTINCT FROM source.quantity * source.unit_price_irr + coalesce((
                SELECT (tax ->> 'amount_irr')::numeric FROM jsonb_array_elements(reviewed #> '{vat,lines}') tax
                WHERE tax ->> 'invoice_line_id' = source.id::text
                    AND didban_purchase_vat_line_capitalized(reviewed -> 'vat', source.id)
            ), 0)
    ) THEN
        RAISE EXCEPTION 'a fixed asset purchase requires an exact debit and all purchase units'
            USING ERRCODE = '23514';
    END IF;
    IF payable_amount IS NULL OR payable_amount - vat_amount IS DISTINCT FROM (
        SELECT coalesce(sum(quantity * unit_price_irr), 0) FROM trade_document_lines
        WHERE company_id = NEW.company_id AND document_id = NEW.purchase_invoice_id AND warehouse_id IS NULL
    ) + (
        SELECT coalesce(sum(cleared_irr), 0) FROM purchase_invoice_allocations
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
            AND line.warehouse_id IS NOT NULL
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
    IF NOT EXISTS (
        SELECT 1 FROM purchase_invoice_allocations allocation
        WHERE allocation.company_id = NEW.company_id AND allocation.invoice_id = NEW.purchase_invoice_id
            AND didban_purchase_vat_line_capitalized(approved -> 'vat', allocation.invoice_line_id)
    ) THEN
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
    IF actual IS DISTINCT FROM (
        SELECT sum(tax.amount_irr) FROM jsonb_to_recordset(approved #> '{vat,lines}') AS tax(
            invoice_line_id uuid, amount_irr numeric
        ) JOIN trade_document_lines source ON source.company_id = NEW.company_id
            AND source.id = tax.invoice_line_id AND source.warehouse_id IS NOT NULL
        WHERE didban_purchase_vat_line_capitalized(approved -> 'vat', tax.invoice_line_id)
    )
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
    IF approved #>> '{vat,capitalized}' = 'true' AND approved ? 'purchase_costs' THEN
        PERFORM didban_verify_purchase_cost_lines(
            NEW.company_id, NEW.id, NEW.current_version, day, approved -> 'purchase_costs'
        );
    END IF;
    RETURN NEW;
END;
$$;
