-- Stage 1: chart of accounts (D25).
--
-- Three fixed coded levels: group (1 digit), general ledger account (2 digits),
-- and subsidiary account (2 digits). A full code joins its level codes, so a
-- subsidiary code has five digits. Postings use subsidiary accounts only. Each
-- subsidiary account names up to two floating detail positions of different
-- detail types. Operating roles map exactly one subsidiary account per company.
-- Every table is company-scoped with forced row-level security on
-- didban_current_company().

CREATE TABLE company_charts (
    company_id uuid PRIMARY KEY REFERENCES companies (id),
    template_code varchar(40) NOT NULL CHECK (length(btrim(template_code)) > 0),
    template_version integer NOT NULL CHECK (template_version >= 1),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE chart_accounts (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES company_charts (company_id),
    level varchar(10) NOT NULL CHECK (level IN ('group', 'general', 'subsidiary')),
    code varchar(5) NOT NULL,
    parent_id uuid,
    title varchar(200) NOT NULL CHECK (length(btrim(title)) > 0),
    normal_balance varchar(6) CHECK (normal_balance IN ('debit', 'credit', 'either')),
    detail1_type varchar(20)
        CHECK (detail1_type IN ('counterparty', 'bank_account', 'cash_box', 'employee')),
    detail1_required boolean NOT NULL DEFAULT false,
    detail2_type varchar(20)
        CHECK (detail2_type IN ('counterparty', 'bank_account', 'cash_box', 'employee')),
    detail2_required boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    has_postings boolean NOT NULL DEFAULT false,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, code),
    FOREIGN KEY (company_id, parent_id) REFERENCES chart_accounts (company_id, id),
    CONSTRAINT chart_accounts_code_shape CHECK (
        (level = 'group' AND code ~ '^[1-9]$')
        OR (level = 'general' AND code ~ '^[1-9][0-9]{2}$' AND right(code, 2) <> '00')
        OR (level = 'subsidiary' AND code ~ '^[1-9][0-9]{4}$' AND right(code, 2) <> '00')
    ),
    CONSTRAINT chart_accounts_root CHECK ((level = 'group') = (parent_id IS NULL)),
    CONSTRAINT chart_accounts_subsidiary_fields CHECK (
        (level = 'subsidiary' AND normal_balance IS NOT NULL)
        OR (
            level <> 'subsidiary'
            AND normal_balance IS NULL
            AND detail1_type IS NULL
            AND detail2_type IS NULL
            AND NOT has_postings
        )
    ),
    CONSTRAINT chart_accounts_detail_positions CHECK (
        (detail1_type IS NOT NULL OR NOT detail1_required)
        AND (detail2_type IS NOT NULL OR NOT detail2_required)
        AND (detail2_type IS NULL OR detail1_type IS NOT NULL)
        AND (detail2_type IS NULL OR detail2_type <> detail1_type)
    )
);

CREATE INDEX chart_accounts_parent ON chart_accounts (company_id, parent_id);

CREATE TABLE chart_account_roles (
    company_id uuid NOT NULL REFERENCES company_charts (company_id),
    role varchar(40) NOT NULL CHECK (role ~ '^[a-z][a-z0-9_]{1,39}$'),
    account_id uuid NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, role),
    FOREIGN KEY (company_id, account_id) REFERENCES chart_accounts (company_id, id)
);

ALTER TABLE company_charts ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_charts FORCE ROW LEVEL SECURITY;
CREATE POLICY company_charts_company_isolation ON company_charts
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE chart_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE chart_accounts FORCE ROW LEVEL SECURITY;
CREATE POLICY chart_accounts_company_isolation ON chart_accounts
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE chart_account_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE chart_account_roles FORCE ROW LEVEL SECURITY;
CREATE POLICY chart_account_roles_company_isolation ON chart_account_roles
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

-- D25: a code extends its parent's code one level down, an account keeps its
-- company and level, a parent with children keeps its code, and an account
-- with postings keeps its code, parent, and posting history.
CREATE FUNCTION didban_check_chart_account() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    parent_level varchar(10);
    parent_code varchar(5);
    expected_level varchar(10);
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.company_id <> OLD.company_id OR NEW.level <> OLD.level THEN
            RAISE EXCEPTION 'account identity cannot change'
                USING ERRCODE = 'check_violation';
        END IF;
        IF OLD.has_postings AND NOT NEW.has_postings THEN
            RAISE EXCEPTION 'posting history cannot be removed'
                USING ERRCODE = 'check_violation';
        END IF;
        IF OLD.has_postings AND (
            NEW.code <> OLD.code OR NEW.parent_id IS DISTINCT FROM OLD.parent_id
        ) THEN
            RAISE EXCEPTION 'account code is fixed after posting'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.code <> OLD.code AND EXISTS (
            SELECT 1 FROM chart_accounts
            WHERE company_id = OLD.company_id AND parent_id = OLD.id
        ) THEN
            RAISE EXCEPTION 'account with children keeps its code'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    IF NEW.level <> 'group' THEN
        expected_level := CASE NEW.level WHEN 'general' THEN 'group' ELSE 'general' END;
        SELECT level, code INTO parent_level, parent_code
        FROM chart_accounts
        WHERE company_id = NEW.company_id AND id = NEW.parent_id;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'parent account not found'
                USING ERRCODE = 'foreign_key_violation';
        END IF;
        IF parent_level <> expected_level THEN
            RAISE EXCEPTION 'parent account has the wrong level'
                USING ERRCODE = 'check_violation';
        END IF;
        IF left(NEW.code, length(parent_code)) <> parent_code THEN
            RAISE EXCEPTION 'account code must extend its parent code'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER chart_accounts_guard
    BEFORE INSERT OR UPDATE ON chart_accounts
    FOR EACH ROW EXECUTE FUNCTION didban_check_chart_account();

-- D25: an operating role points to a subsidiary account.
CREATE FUNCTION didban_check_chart_account_role() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM chart_accounts
        WHERE company_id = NEW.company_id AND id = NEW.account_id AND level = 'subsidiary'
    ) THEN
        RAISE EXCEPTION 'operating role needs a subsidiary account'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER chart_account_roles_guard
    BEFORE INSERT OR UPDATE ON chart_account_roles
    FOR EACH ROW EXECUTE FUNCTION didban_check_chart_account_role();
