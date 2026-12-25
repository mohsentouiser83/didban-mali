DO $$
DECLARE
    company_row record;
BEGIN
    FOR company_row IN SELECT id FROM companies LOOP
        PERFORM set_config('didban.company_id', company_row.id::text, true);
        WITH changes AS (
            SELECT p.id, p.permissions AS previous,
                COALESCE((
                    SELECT jsonb_agg(DISTINCT grant_pair ORDER BY grant_pair)
                    FROM (
                        SELECT CASE WHEN entry->>1 = 'approve_commission'
                            THEN jsonb_build_array('sales_commissions', 'approve')
                            ELSE entry END AS grant_pair
                        FROM jsonb_array_elements(p.permissions) entry
                        WHERE entry->>1 NOT IN ('import', 'approve_discount')
                    ) grants
                ), '[]'::jsonb) AS revised
            FROM access_profiles p
            WHERE p.company_id = company_row.id
              AND EXISTS (
                  SELECT 1 FROM jsonb_array_elements(p.permissions) entry
                  WHERE entry->>1 IN ('import', 'approve_discount', 'approve_commission')
              )
        ), updated AS (
            UPDATE access_profiles p
            SET permissions = changes.revised, version = p.version + 1
            FROM changes
            WHERE p.company_id = company_row.id AND p.id = changes.id
            RETURNING p.id, p.version, changes.previous, p.permissions
        )
        INSERT INTO access_audit_events (id, company_id, event, detail)
        SELECT gen_random_uuid(), company_row.id, 'access_profile.actions_migrated',
            jsonb_build_object('profile_id', id, 'version', version,
                'before', previous, 'after', permissions)
        FROM updated;
    END LOOP;
    PERFORM set_config('didban.company_id', '', true);
END $$;
