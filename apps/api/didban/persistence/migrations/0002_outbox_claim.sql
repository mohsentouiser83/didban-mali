-- Worker claim: installation-wide discovery of due work across company scopes.
-- SECURITY DEFINER lets the restricted application role claim due messages
-- without reading their payloads. Each claimed message is then processed inside
-- its own company scope, where row-level security applies again.

CREATE FUNCTION didban_claim_outbox(batch_size integer, lease_seconds integer)
RETURNS TABLE (id uuid, company_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    RETURN QUERY
    WITH due AS (
        SELECT m.id
        FROM outbox_messages m
        WHERE (m.status = 'pending' AND m.available_at <= now())
           OR (m.status = 'processing' AND m.locked_until < now())
        ORDER BY m.available_at, m.id
        LIMIT batch_size
        FOR UPDATE SKIP LOCKED
    )
    UPDATE outbox_messages m
    SET status = 'processing',
        attempts = m.attempts + 1,
        locked_until = now() + make_interval(secs => lease_seconds)
    FROM due
    WHERE m.id = due.id
    RETURNING m.id, m.company_id;
END;
$$;

REVOKE ALL ON FUNCTION didban_claim_outbox(integer, integer) FROM PUBLIC;
