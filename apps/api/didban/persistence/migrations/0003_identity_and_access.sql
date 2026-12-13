-- Stage 1: identity, companies, branches, memberships, and company-scoped access.
--
-- Installation-level tables (organizations, users, auth_sessions, companies) are
-- read through application services. Company-scoped tables use row-level
-- security on didban_current_company(), like outbox_messages.

CREATE TABLE organizations (
    id uuid PRIMARY KEY,
    name varchar(200) NOT NULL CHECK (length(btrim(name)) > 0),
    created_at timestamptz NOT NULL DEFAULT now()
);
-- One organization per private installation.
CREATE UNIQUE INDEX organizations_single ON organizations ((true));

CREATE TABLE users (
    id uuid PRIMARY KEY,
    email varchar(254) NOT NULL
        CHECK (email = lower(btrim(email)) AND position('@' IN email) > 1),
    display_name varchar(120) NOT NULL CHECK (length(btrim(display_name)) > 0),
    passphrase_hash text NOT NULL,
    is_installation_admin boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    failed_attempts integer NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
    locked_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email ON users (email);

-- Only the SHA-256 digest of a session token is stored.
CREATE TABLE auth_sessions (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id),
    token_hash char(64) NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz
);
CREATE INDEX auth_sessions_user ON auth_sessions (user_id);

CREATE TABLE companies (
    id uuid PRIMARY KEY,
    organization_id uuid NOT NULL REFERENCES organizations (id),
    name varchar(200) NOT NULL CHECK (length(btrim(name)) > 0),
    profile varchar(20) NOT NULL CHECK (profile IN ('commercial', 'manufacturing')),
    status varchar(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE branches (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    code varchar(20) NOT NULL CHECK (length(btrim(code)) > 0),
    name varchar(200) NOT NULL CHECK (length(btrim(name)) > 0),
    is_active boolean NOT NULL DEFAULT true,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, code)
);

CREATE TABLE memberships (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    user_id uuid NOT NULL REFERENCES users (id),
    role varchar(20) NOT NULL
        CHECK (role IN ('finance_manager', 'advisor', 'owner', 'viewer')),
    branch_scope varchar(10) NOT NULL DEFAULT 'all' CHECK (branch_scope IN ('all', 'selected')),
    is_active boolean NOT NULL DEFAULT true,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, user_id)
);

CREATE TABLE membership_branches (
    company_id uuid NOT NULL,
    membership_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    PRIMARY KEY (membership_id, branch_id),
    FOREIGN KEY (company_id, membership_id) REFERENCES memberships (company_id, id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id)
);

-- An explicit member override takes precedence over the role default.
CREATE TABLE permission_overrides (
    company_id uuid NOT NULL,
    membership_id uuid NOT NULL,
    module varchar(40) NOT NULL,
    action varchar(20) NOT NULL,
    effect varchar(5) NOT NULL CHECK (effect IN ('allow', 'deny')),
    granted_by uuid NOT NULL REFERENCES users (id),
    granted_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (membership_id, module, action),
    FOREIGN KEY (company_id, membership_id) REFERENCES memberships (company_id, id)
);

-- Append-only. company_id IS NULL marks installation-level events.
CREATE TABLE access_audit_events (
    id uuid PRIMARY KEY,
    company_id uuid REFERENCES companies (id),
    actor_user_id uuid REFERENCES users (id),
    subject_user_id uuid REFERENCES users (id),
    event varchar(60) NOT NULL,
    detail jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX access_audit_events_company ON access_audit_events (company_id, created_at);

-- Company isolation.
ALTER TABLE branches ENABLE ROW LEVEL SECURITY;
ALTER TABLE branches FORCE ROW LEVEL SECURITY;
CREATE POLICY branches_company_isolation ON branches
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE memberships FORCE ROW LEVEL SECURITY;
CREATE POLICY memberships_company_isolation ON memberships
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE membership_branches ENABLE ROW LEVEL SECURITY;
ALTER TABLE membership_branches FORCE ROW LEVEL SECURITY;
CREATE POLICY membership_branches_company_isolation ON membership_branches
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE permission_overrides ENABLE ROW LEVEL SECURITY;
ALTER TABLE permission_overrides FORCE ROW LEVEL SECURITY;
CREATE POLICY permission_overrides_company_isolation ON permission_overrides
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE access_audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_audit_events FORCE ROW LEVEL SECURITY;
CREATE POLICY access_audit_events_company_isolation ON access_audit_events
    USING (
        (company_id IS NULL AND didban_current_company() IS NULL)
        OR company_id = didban_current_company()
    )
    WITH CHECK (
        (company_id IS NULL AND didban_current_company() IS NULL)
        OR company_id = didban_current_company()
    );

-- The viewer role can never receive confidential payroll access.
CREATE FUNCTION didban_check_payroll_override() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.module = 'payroll' AND NEW.effect = 'allow' AND EXISTS (
        SELECT 1 FROM memberships m WHERE m.id = NEW.membership_id AND m.role = 'viewer'
    ) THEN
        RAISE EXCEPTION 'viewer role cannot receive payroll access'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER permission_overrides_payroll_guard
    BEFORE INSERT OR UPDATE ON permission_overrides
    FOR EACH ROW EXECUTE FUNCTION didban_check_payroll_override();

CREATE FUNCTION didban_check_viewer_role() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.role = 'viewer' AND EXISTS (
        SELECT 1 FROM permission_overrides o
        WHERE o.membership_id = NEW.id AND o.module = 'payroll' AND o.effect = 'allow'
    ) THEN
        RAISE EXCEPTION 'viewer role cannot keep payroll access'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER memberships_viewer_payroll_guard
    BEFORE UPDATE OF role ON memberships
    FOR EACH ROW EXECUTE FUNCTION didban_check_viewer_role();

-- Company switcher: a user's active memberships across company scopes.
CREATE FUNCTION didban_user_companies(p_user_id uuid)
RETURNS TABLE (company_id uuid, name varchar, profile varchar, role varchar)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT c.id, c.name, c.profile, m.role
    FROM memberships m
    JOIN companies c ON c.id = m.company_id
    WHERE m.user_id = p_user_id AND m.is_active AND c.status = 'active'
    ORDER BY c.name, c.id
$$;
REVOKE ALL ON FUNCTION didban_user_companies(uuid) FROM PUBLIC;
