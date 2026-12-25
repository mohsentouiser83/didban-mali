CREATE TABLE system_activity (
    id uuid PRIMARY KEY,
    company_id uuid REFERENCES companies (id),
    actor_user_id uuid REFERENCES users (id),
    channel varchar(16) NOT NULL CHECK (channel IN ('application', 'telegram', 'bale', 'system')),
    operation varchar(300) NOT NULL,
    method varchar(8),
    status_code smallint CHECK (status_code BETWEEN 100 AND 599),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX system_activity_recent ON system_activity (created_at DESC, id DESC);

-- Carry forward the event metadata while leaving the source evidence in its
-- existing scoped audit trail. The migration restores FORCE before commit.
ALTER TABLE access_audit_events NO FORCE ROW LEVEL SECURITY;
INSERT INTO system_activity (id, company_id, actor_user_id, channel, operation, created_at)
SELECT id, company_id, actor_user_id, 'system', event, created_at FROM access_audit_events;
ALTER TABLE access_audit_events FORCE ROW LEVEL SECURITY;

ALTER TABLE system_activity ENABLE ROW LEVEL SECURITY;
ALTER TABLE system_activity FORCE ROW LEVEL SECURITY;

CREATE POLICY system_activity_append ON system_activity FOR INSERT WITH CHECK (true);
CREATE POLICY system_activity_admin_read ON system_activity FOR SELECT USING (
    EXISTS (
        SELECT 1 FROM users
        WHERE id = nullif(current_setting('didban.activity_viewer', true), '')::uuid
          AND is_active AND is_installation_admin
    )
);
