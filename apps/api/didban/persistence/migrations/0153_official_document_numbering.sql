-- D60: one rollout policy per fiscal year, pinned before its first issuance.
ALTER TABLE fiscal_periods ADD COLUMN requires_opening_sequence boolean NOT NULL DEFAULT true;
ALTER TABLE fiscal_periods NO FORCE ROW LEVEL SECURITY;
ALTER TABLE document_number_series NO FORCE ROW LEVEL SECURITY;

UPDATE fiscal_periods AS period
SET requires_opening_sequence = false
FROM document_number_series AS series
WHERE series.company_id = period.company_id AND series.fiscal_year = period.fiscal_year
  AND series.document_type = 'journal' AND series.last_number > 0;

-- D61: preserve every issued number and allow the same display number in distinct types.
ALTER TABLE document_number_series
    DROP CONSTRAINT document_number_series_company_id_fiscal_year_prefix_key,
    DROP CONSTRAINT document_number_series_prefix_check,
    ADD CONSTRAINT document_number_series_prefix_check
        CHECK (prefix ~ '^[A-Z][A-Z0-9]{0,9}$' OR (
            prefix = '' AND document_type NOT IN ('journal', 'sales_invoice')
        ));

UPDATE document_number_series
SET prefix = '', digits = CASE WHEN version = 1 THEN 4 ELSE digits END,
    version = version + 1
WHERE document_type NOT IN ('journal', 'sales_invoice') AND last_number = 0;

ALTER TABLE document_number_series FORCE ROW LEVEL SECURITY;
ALTER TABLE fiscal_periods FORCE ROW LEVEL SECURITY;

ALTER TABLE issued_document_numbers
    DROP CONSTRAINT issued_document_numbers_company_id_fiscal_year_number_key,
    ADD CONSTRAINT issued_document_numbers_type_display_key
        UNIQUE (company_id, document_type, fiscal_year, number);

CREATE OR REPLACE FUNCTION didban_guard_journal_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    revision journal_versions%ROWTYPE;
    period fiscal_periods%ROWTYPE;
    period_month fiscal_months%ROWTYPE;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.current_version <> 1 OR NEW.posted_at IS NOT NULL THEN
            RAISE EXCEPTION 'journal must start as a draft' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.posted_at IS NOT NULL OR (
        NEW.id, NEW.company_id, NEW.kind, NEW.request_key, NEW.request_digest,
        NEW.source_id, NEW.template_origin_id, NEW.reverses_id, NEW.replaces_id, NEW.created_by, NEW.created_at
    ) IS DISTINCT FROM (
        OLD.id, OLD.company_id, OLD.kind, OLD.request_key, OLD.request_digest,
        OLD.source_id, OLD.template_origin_id, OLD.reverses_id, OLD.replaces_id, OLD.created_by, OLD.created_at
    ) THEN
        RAISE EXCEPTION 'journal identity and posting history are fixed'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.posted_at IS NULL THEN
        IF NEW.current_version <> OLD.current_version + 1 THEN
            RAISE EXCEPTION 'journal revisions must be consecutive'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    SELECT * INTO revision FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    SELECT * INTO period FROM fiscal_periods
    WHERE company_id = NEW.company_id AND fiscal_year = revision.fiscal_year
    FOR SHARE;
    SELECT * INTO period_month FROM fiscal_months
    WHERE company_id = NEW.company_id AND fiscal_year = revision.fiscal_year
      AND revision.document_date BETWEEN start_date AND end_date
    FOR SHARE;
    IF NEW.current_version <> OLD.current_version
        OR NEW.approval->>'digest' IS DISTINCT FROM revision.digest
        OR period.is_closed IS DISTINCT FROM false
        OR NEW.posted_period_version IS DISTINCT FROM period.version
        OR period_month.is_closed IS DISTINCT FROM false
        OR NEW.posted_month_version IS DISTINCT FROM period_month.version
        OR NOT (revision.document_date BETWEEN period.start_date AND period.end_date)
        OR (period.requires_opening_sequence AND NEW.sequence = 1 AND NEW.kind <> 'opening')
        OR (NOT (
            (NEW.kind = 'opening' AND revision.is_opening
                AND revision.operation->>'zero_opening' IS NOT DISTINCT FROM 'true')
            OR (NEW.kind = 'reversal' AND revision.is_opening
                AND EXISTS (
                    SELECT 1 FROM journals AS source
                    JOIN journal_versions AS original ON original.company_id = source.company_id
                        AND original.journal_id = source.id AND original.version = source.current_version
                    WHERE source.company_id = NEW.company_id AND source.id = NEW.reverses_id
                        AND source.kind = 'opening' AND source.posted_at IS NOT NULL
                        AND original.operation->>'zero_opening' = 'true'
                ))
        ) AND NOT EXISTS (
            SELECT 1 FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version AND NOT is_replacement
        ))
        OR EXISTS (
            SELECT 1 FROM journal_lines AS line
            JOIN chart_accounts AS account
              ON account.company_id = line.company_id AND account.id = line.account_id
            WHERE line.company_id = NEW.company_id AND line.journal_id = NEW.id
              AND line.version = NEW.current_version
              AND (account.level <> 'subsidiary' OR account.code <> line.account_code)
        )
        OR EXISTS (
            SELECT 1 FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version
            GROUP BY is_replacement
            HAVING sum(CASE side WHEN 'debit' THEN amount_irr ELSE -amount_irr END) <> 0
        ) THEN
        RAISE EXCEPTION 'posting requires an approved balanced revision in an open period'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
