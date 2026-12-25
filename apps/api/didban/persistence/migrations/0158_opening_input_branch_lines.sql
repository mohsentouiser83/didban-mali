-- The company has one approved opening. Its immutable revision also seals the
-- branch of each line when the year-end balance spans several branch scopes.
CREATE OR REPLACE FUNCTION didban_guard_fiscal_branch_lines() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    reviewed journal_versions%ROWTYPE;
    scopes jsonb;
    original_scopes jsonb;
    workflow text;
BEGIN
    SELECT * INTO STRICT reviewed FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    scopes := reviewed.operation -> 'branch_ids_by_position';
    workflow := reviewed.operation ->> 'workflow';
    IF NEW.reverses_id IS NOT NULL THEN
        SELECT revision.operation -> 'branch_ids_by_position' INTO original_scopes
        FROM journals AS journal JOIN journal_versions AS revision ON revision.company_id = journal.company_id
          AND revision.journal_id = journal.id AND revision.version = journal.current_version
        WHERE journal.company_id = NEW.company_id AND journal.id = NEW.reverses_id;
        IF scopes IS DISTINCT FROM original_scopes THEN
            RAISE EXCEPTION 'a year-end reversal must preserve the branch of every original line'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF scopes IS NULL THEN
        RETURN NEW;
    END IF;
    IF reviewed.branch_id IS NOT NULL OR jsonb_typeof(scopes) <> 'array'
       OR NOT coalesce(
           (workflow = 'fiscal_year_close' AND NEW.kind = 'closing' AND NOT reviewed.is_opening)
           OR (workflow = 'fiscal_carryforward' AND NEW.kind = 'opening' AND reviewed.is_opening)
           OR (workflow IS NULL AND NEW.kind = 'opening' AND reviewed.is_opening
               AND NEW.reverses_id IS NULL
               AND reviewed.operation ->> 'opening_inputs' ~ '^[0-9a-f]{64}$')
           OR (workflow = 'fiscal_year_close_reversal' AND NEW.reverses_id IS NOT NULL AND NOT reviewed.is_opening)
           OR (workflow = 'fiscal_carryforward_reversal' AND NEW.reverses_id IS NOT NULL AND reviewed.is_opening),
           false
       )
       OR EXISTS (
           SELECT 1 FROM journal_lines WHERE company_id = NEW.company_id
             AND journal_id = NEW.id AND version = NEW.current_version AND is_replacement
       )
       OR jsonb_array_length(scopes) <> (SELECT count(*) FROM journal_lines
           WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version)
       OR EXISTS (
           SELECT 1
           FROM jsonb_array_elements_text(scopes) WITH ORDINALITY AS scope(branch_code, position)
           LEFT JOIN branches AS branch ON branch.company_id = NEW.company_id
             AND branch.id::text = scope.branch_code
           LEFT JOIN journal_lines AS line ON line.company_id = NEW.company_id AND line.journal_id = NEW.id
             AND line.version = NEW.current_version AND line.position = scope.position
           WHERE line.position IS NULL OR (scope.branch_code IS NOT NULL AND branch.id IS NULL)
       )
       OR EXISTS (
           SELECT 1 FROM journal_lines
           WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version
           GROUP BY scopes ->> (position - 1)
           HAVING sum(CASE side WHEN 'debit' THEN amount_irr ELSE -amount_irr END) <> 0
       ) THEN
        RAISE EXCEPTION 'a year-end journal must have balanced, company-scoped branch lines'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
