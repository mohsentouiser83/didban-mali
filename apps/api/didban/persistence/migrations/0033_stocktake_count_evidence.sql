-- Preserve the earlier count records and distinguish ledger-based counts.
ALTER TABLE inventory_stocktakes
    ADD COLUMN branch_id uuid,
    ADD COLUMN ledger_based boolean NOT NULL DEFAULT false,
    ADD COLUMN request_key varchar(120),
    ADD COLUMN request_digest varchar(64),
    ADD CONSTRAINT stocktake_branch_fk
        FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    ADD CONSTRAINT stocktake_request_key_unique UNIQUE (company_id, request_key),
    ADD CONSTRAINT stocktake_request_evidence CHECK (
        (request_key IS NULL AND request_digest IS NULL)
        OR (request_key IS NOT NULL AND request_digest IS NOT NULL
            AND request_digest ~ '^[0-9a-f]{64}$')
    ),
    ADD CONSTRAINT stocktake_verified_status CHECK (
        NOT ledger_based
        OR (status = 'draft' AND posted_by IS NULL AND posted_at IS NULL)
        OR (status = 'confirmed' AND posted_by IS NOT NULL AND posted_at IS NOT NULL)
    );

ALTER TABLE inventory_stocktake_lines
    ADD COLUMN stock_state varchar(12) NOT NULL DEFAULT 'available'
        CHECK (stock_state IN ('available', 'quarantined')),
    ADD COLUMN cutoff_posting_sequence bigint CHECK (cutoff_posting_sequence > 0);

ALTER TABLE inventory_stocktakes ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_stocktakes FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_stocktake_company ON inventory_stocktakes
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
ALTER TABLE inventory_stocktake_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE inventory_stocktake_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY inventory_stocktake_line_company ON inventory_stocktake_lines
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_confirm_stocktake_count() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NOT NEW.ledger_based OR NEW.status <> 'draft' OR NEW.version <> 1 THEN
            RAISE EXCEPTION 'new stocktakes must start as ledger-based drafts'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status <> 'draft' OR NEW.version <> OLD.version + 1 OR NOT OLD.ledger_based
        OR NEW.status <> 'confirmed'
        OR NOT EXISTS (
            SELECT 1 FROM inventory_stocktake_lines
            WHERE company_id = NEW.company_id AND stocktake_id = NEW.id
        )
        OR EXISTS (
            SELECT 1 FROM inventory_stocktake_lines
            WHERE company_id = NEW.company_id AND stocktake_id = NEW.id
              AND counted_quantity <> expected_quantity
        )
    THEN
        RAISE EXCEPTION 'only an unchanged ledger-based count without variances can be confirmed'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_stocktake_confirm_guard BEFORE INSERT OR UPDATE ON inventory_stocktakes
    FOR EACH ROW EXECUTE FUNCTION didban_confirm_stocktake_count();

CREATE FUNCTION didban_stocktake_count_line_draft() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM inventory_stocktakes
    WHERE company_id = NEW.company_id AND id = NEW.stocktake_id
      AND ledger_based AND status = 'draft'
    FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'count lines require a ledger-based stocktake draft'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER inventory_stocktake_line_draft_guard BEFORE INSERT ON inventory_stocktake_lines
    FOR EACH ROW EXECUTE FUNCTION didban_stocktake_count_line_draft();
