CREATE TABLE fiscal_carryforwards (
    company_id uuid NOT NULL,
    closing_journal_id uuid NOT NULL,
    opening_journal_id uuid,
    source_year smallint NOT NULL,
    target_year smallint NOT NULL CHECK (target_year = source_year + 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, closing_journal_id),
    UNIQUE (company_id, opening_journal_id),
    FOREIGN KEY (company_id, closing_journal_id) REFERENCES journals (company_id, id),
    FOREIGN KEY (company_id, opening_journal_id) REFERENCES journals (company_id, id),
    FOREIGN KEY (company_id, source_year) REFERENCES fiscal_periods (company_id, fiscal_year),
    FOREIGN KEY (company_id, target_year) REFERENCES fiscal_periods (company_id, fiscal_year)
);
CREATE INDEX fiscal_carryforwards_source
    ON fiscal_carryforwards (company_id, source_year, created_at DESC);
CREATE INDEX fiscal_carryforwards_target ON fiscal_carryforwards (company_id, target_year);

ALTER TABLE fiscal_carryforwards ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_carryforwards FORCE ROW LEVEL SECURITY;
CREATE POLICY fiscal_carryforwards_company ON fiscal_carryforwards
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_fiscal_carryforward() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM journals AS closing
        JOIN journal_versions AS closed_version
          ON closed_version.company_id = closing.company_id
         AND closed_version.journal_id = closing.id
         AND closed_version.version = closing.current_version
        WHERE closing.company_id = NEW.company_id AND closing.id = NEW.closing_journal_id
          AND closing.kind = 'closing' AND closing.posted_at IS NOT NULL
          AND closed_version.fiscal_year = NEW.source_year
          AND closed_version.operation->>'workflow' = 'fiscal_year_close'
          AND (NEW.opening_journal_id IS NULL OR EXISTS (
              SELECT 1 FROM journals AS opening
              JOIN journal_versions AS opened_version
                ON opened_version.company_id = opening.company_id
               AND opened_version.journal_id = opening.id
               AND opened_version.version = opening.current_version
              WHERE opening.company_id = NEW.company_id AND opening.id = NEW.opening_journal_id
                AND opening.kind = 'opening' AND opening.posted_at IS NULL
                AND opened_version.fiscal_year = NEW.target_year AND opened_version.is_opening
                AND opened_version.operation->>'workflow' = 'fiscal_carryforward'
                AND opened_version.operation->>'closing_journal_id' = closing.id::text
                AND opened_version.operation->>'closing_digest' = closed_version.digest::text
          ))
    ) THEN
        RAISE EXCEPTION 'a fiscal carryforward requires the approved closing and its opening draft'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER fiscal_carryforwards_guard BEFORE INSERT ON fiscal_carryforwards
    FOR EACH ROW EXECUTE FUNCTION didban_guard_fiscal_carryforward();
