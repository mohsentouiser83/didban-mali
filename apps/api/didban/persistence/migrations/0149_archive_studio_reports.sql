ALTER TABLE studio_reports ADD COLUMN archived_at timestamptz;
ALTER TABLE studio_reports ADD COLUMN archived_by uuid REFERENCES users (id);
DO $$
DECLARE
    company_row record;
BEGIN
    FOR company_row IN SELECT id FROM companies LOOP
        PERFORM set_config('didban.company_id', company_row.id::text, true);
        UPDATE access_profiles
        SET permissions = permissions || '[["report_studio", "delete"]]'::jsonb,
            version = version + 1
        WHERE company_id = company_row.id
          AND permissions @> '[["reports", "delete"]]'::jsonb
          AND NOT permissions @> '[["report_studio", "delete"]]'::jsonb;
    END LOOP;
    PERFORM set_config('didban.company_id', '', true);
END $$;
