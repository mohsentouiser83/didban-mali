-- A journal keeps every draft revision and its source amounts. Only current,
-- posted revisions affect the ledger. Posting changes the journal header once.
CREATE TABLE journals (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    request_key varchar(120) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest char(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    kind varchar(12) NOT NULL CHECK (
        kind IN ('manual', 'opening', 'closing', 'template', 'reversal', 'replacement')
    ),
    current_version integer NOT NULL CHECK (current_version >= 1),
    source_id uuid,
    template_origin_id uuid,
    reverses_id uuid,
    replaces_id uuid,
    number varchar(30),
    sequence bigint CHECK (sequence > 0),
    posted_period_version integer CHECK (posted_period_version >= 1),
    approval jsonb,
    posted_by uuid REFERENCES users (id),
    posted_at timestamptz,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, number),
    UNIQUE (company_id, request_key),
    UNIQUE (company_id, source_id),
    FOREIGN KEY (company_id, template_origin_id) REFERENCES journals (company_id, id),
    FOREIGN KEY (company_id, reverses_id) REFERENCES journals (company_id, id),
    FOREIGN KEY (company_id, replaces_id) REFERENCES journals (company_id, id),
    CHECK ((kind = 'reversal') = (reverses_id IS NOT NULL)),
    CHECK ((kind = 'replacement') = (replaces_id IS NOT NULL)),
    CHECK (reverses_id IS DISTINCT FROM id AND replaces_id IS DISTINCT FROM id
        AND template_origin_id IS DISTINCT FROM id),
    CHECK (template_origin_id IS NULL OR kind = 'template'),
    CHECK ((number IS NULL AND sequence IS NULL AND posted_period_version IS NULL
        AND approval IS NULL AND posted_by IS NULL AND posted_at IS NULL)
        OR (number IS NOT NULL AND sequence IS NOT NULL AND posted_period_version IS NOT NULL
        AND approval IS NOT NULL AND posted_by IS NOT NULL AND posted_at IS NOT NULL))
);
CREATE UNIQUE INDEX journals_one_posted_reversal
    ON journals (company_id, reverses_id) WHERE posted_at IS NOT NULL AND reverses_id IS NOT NULL;
CREATE UNIQUE INDEX journals_one_posted_replacement
    ON journals (company_id, replaces_id) WHERE posted_at IS NOT NULL AND replaces_id IS NOT NULL;
CREATE INDEX journals_posted_company ON journals (company_id, id) WHERE posted_at IS NOT NULL;

CREATE TABLE journal_versions (
    company_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    digest char(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    document_date date NOT NULL,
    fiscal_year smallint NOT NULL,
    branch_id uuid,
    description varchar(500) NOT NULL,
    correction_reason varchar(500) CHECK (length(btrim(correction_reason)) > 0),
    replacement_description varchar(500),
    is_opening boolean NOT NULL,
    is_confidential boolean NOT NULL,
    display_unit varchar(3) NOT NULL CHECK (display_unit IN ('IRR', 'IRT')),
    settings_version integer NOT NULL,
    template jsonb NOT NULL,
    policy_version varchar(40) NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, journal_id, version),
    FOREIGN KEY (company_id, journal_id) REFERENCES journals (company_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (company_id, fiscal_year) REFERENCES fiscal_periods (company_id, fiscal_year),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, settings_version)
        REFERENCES company_settings_versions (company_id, version),
    CHECK (replacement_description IS NULL OR correction_reason IS NOT NULL)
);
CREATE INDEX journal_versions_period ON journal_versions (company_id, fiscal_year, document_date);

ALTER TABLE journals ADD CONSTRAINT journals_current_version
    FOREIGN KEY (company_id, id, current_version)
    REFERENCES journal_versions (company_id, journal_id, version);

CREATE TABLE journal_lines (
    company_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    version integer NOT NULL,
    is_replacement boolean NOT NULL,
    position integer NOT NULL CHECK (position >= 1),
    account_id uuid NOT NULL,
    account_code varchar(5) NOT NULL CHECK (account_code ~ '^[1-9][0-9]{4}$'),
    account_title varchar(200) NOT NULL,
    normal_balance varchar(6) NOT NULL CHECK (normal_balance IN ('debit', 'credit', 'either')),
    side varchar(6) NOT NULL CHECK (side IN ('debit', 'credit')),
    -- D29: whole rials only. A toman amount may carry one decimal place.
    amount varchar(32) NOT NULL CHECK (amount ~ '^[0-9]{1,24}(\.[0-9])?$'),
    unit varchar(5) NOT NULL CHECK (unit IN ('rial', 'toman')),
    amount_irr numeric(26, 0) NOT NULL CHECK (amount_irr > 0),
    description varchar(500),
    detail1_id uuid,
    detail2_id uuid,
    project_id uuid,
    cost_center_id uuid,
    sales_channel_id uuid,
    detail1_label varchar(240),
    detail2_label varchar(240),
    project_label varchar(240),
    cost_center_label varchar(240),
    sales_channel_label varchar(240),
    PRIMARY KEY (company_id, journal_id, version, is_replacement, position),
    FOREIGN KEY (company_id, journal_id, version)
        REFERENCES journal_versions (company_id, journal_id, version),
    FOREIGN KEY (company_id, account_id) REFERENCES chart_accounts (company_id, id),
    FOREIGN KEY (company_id, detail1_id) REFERENCES master_data_records (company_id, id),
    FOREIGN KEY (company_id, detail2_id) REFERENCES master_data_records (company_id, id),
    FOREIGN KEY (company_id, project_id) REFERENCES master_data_records (company_id, id),
    FOREIGN KEY (company_id, cost_center_id) REFERENCES master_data_records (company_id, id),
    FOREIGN KEY (company_id, sales_channel_id) REFERENCES master_data_records (company_id, id),
    CHECK (detail1_id IS NULL OR detail2_id IS NULL OR detail1_id <> detail2_id),
    CHECK (unit = 'toman' OR strpos(amount, '.') = 0),
    CHECK (amount::numeric * CASE unit WHEN 'toman' THEN 10 ELSE 1 END = amount_irr)
);
CREATE INDEX journal_lines_by_account ON journal_lines (company_id, account_id, journal_id);

ALTER TABLE journals ENABLE ROW LEVEL SECURITY;
ALTER TABLE journals FORCE ROW LEVEL SECURITY;
CREATE POLICY journals_company_isolation ON journals
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE journal_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE journal_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY journal_versions_company_isolation ON journal_versions
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE journal_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE journal_lines FORCE ROW LEVEL SECURITY;
CREATE POLICY journal_lines_company_isolation ON journal_lines
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_new_journal_revision() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    parent journals%ROWTYPE;
BEGIN
    SELECT * INTO parent FROM journals
    WHERE company_id = NEW.company_id AND id = NEW.journal_id
    FOR UPDATE;
    IF parent.posted_at IS NOT NULL OR NEW.version <> coalesce(parent.current_version, 0) + 1 THEN
        RAISE EXCEPTION 'journal revision is fixed' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journal_versions_immutable
    BEFORE INSERT ON journal_versions
    FOR EACH ROW EXECUTE FUNCTION didban_guard_new_journal_revision();

CREATE TRIGGER journal_lines_immutable
    BEFORE INSERT ON journal_lines
    FOR EACH ROW EXECUTE FUNCTION didban_guard_new_journal_revision();

CREATE FUNCTION didban_guard_journal_transition() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    revision journal_versions%ROWTYPE;
    period fiscal_periods%ROWTYPE;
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
    IF NEW.current_version <> OLD.current_version
        OR NEW.approval->>'digest' IS DISTINCT FROM revision.digest
        OR period.is_closed IS DISTINCT FROM false
        OR NEW.posted_period_version IS DISTINCT FROM period.version
        OR NOT (revision.document_date BETWEEN period.start_date AND period.end_date)
        OR NOT EXISTS (
            SELECT 1 FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version AND NOT is_replacement
        )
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

CREATE TRIGGER journals_transitions
    BEFORE INSERT OR UPDATE ON journals
    FOR EACH ROW EXECUTE FUNCTION didban_guard_journal_transition();
