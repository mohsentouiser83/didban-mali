-- Stage 1: company settings (D24).
--
-- Versioned legal and tax identity, display unit, fiscal-year start, branch tax
-- units, document numbering, and document templates. Every table is
-- company-scoped with forced row-level security on didban_current_company().
-- Identifier checks are technical shape checks; their statutory formats are
-- verified under D10 before acceptance.

CREATE TABLE company_settings (
    company_id uuid PRIMARY KEY REFERENCES companies (id),
    entity_type varchar(10) NOT NULL DEFAULT 'legal' CHECK (entity_type IN ('legal', 'natural')),
    legal_name varchar(200) NOT NULL CHECK (length(btrim(legal_name)) > 0),
    national_id varchar(11) CHECK (national_id ~ '^[0-9]{11}$'),
    registration_number varchar(20) CHECK (registration_number ~ '^[0-9]{1,20}$'),
    owner_national_code varchar(10) CHECK (owner_national_code ~ '^[0-9]{10}$'),
    economic_code varchar(14) CHECK (economic_code ~ '^[0-9]{11,14}$'),
    postal_code varchar(10) CHECK (postal_code ~ '^[0-9]{10}$'),
    address varchar(500),
    phone varchar(30),
    display_unit varchar(3) NOT NULL DEFAULT 'IRR' CHECK (display_unit IN ('IRR', 'IRT')),
    fiscal_year_start_month smallint NOT NULL DEFAULT 1
        CHECK (fiscal_year_start_month BETWEEN 1 AND 12),
    fiscal_calendar_locked boolean NOT NULL DEFAULT false,
    letterhead_footer varchar(500),
    logo_storage_key varchar(200),
    logo_sha256 char(64),
    logo_content_type varchar(40) CHECK (logo_content_type IN ('image/png', 'image/jpeg')),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    -- Each entity type carries its own identifiers only.
    CHECK (
        (entity_type = 'legal' AND owner_national_code IS NULL)
        OR (entity_type = 'natural' AND national_id IS NULL AND registration_number IS NULL)
    ),
    CHECK ((logo_storage_key IS NULL) = (logo_sha256 IS NULL)),
    CHECK ((logo_storage_key IS NULL) = (logo_content_type IS NULL))
);

-- Append-only snapshot of every settings version, referenced by documents and
-- reports through (company_id, version).
CREATE TABLE company_settings_versions (
    company_id uuid NOT NULL REFERENCES companies (id),
    version integer NOT NULL CHECK (version >= 1),
    snapshot jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, version)
);

CREATE TABLE branch_tax_units (
    company_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    tax_branch_code varchar(10) NOT NULL CHECK (tax_branch_code ~ '^[0-9]{1,10}$'),
    postal_code varchar(10) CHECK (postal_code ~ '^[0-9]{10}$'),
    address varchar(500),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, branch_id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    UNIQUE (company_id, tax_branch_code)
);

-- One series per document type and fiscal year. Its settings apply to that
-- year only and change only while no number has been issued in it. Gapless
-- issuance updates last_number inside the document's own transaction, so a
-- rollback leaves no gap. A new year's series starts from the latest settings.
CREATE TABLE document_number_series (
    company_id uuid NOT NULL REFERENCES companies (id),
    document_type varchar(40) NOT NULL CHECK (document_type ~ '^[a-z][a-z0-9_]{1,39}$'),
    fiscal_year smallint NOT NULL CHECK (fiscal_year BETWEEN 1300 AND 1700),
    prefix varchar(10) NOT NULL CHECK (prefix ~ '^[A-Z][A-Z0-9]{0,9}$'),
    digits smallint NOT NULL DEFAULT 6 CHECK (digits BETWEEN 3 AND 10),
    last_number bigint NOT NULL DEFAULT 0 CHECK (last_number >= 0),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, document_type, fiscal_year),
    UNIQUE (company_id, fiscal_year, prefix),
    CHECK (last_number < power(10::numeric, digits))
);

CREATE TABLE document_templates (
    company_id uuid NOT NULL REFERENCES companies (id),
    document_type varchar(40) NOT NULL CHECK (document_type ~ '^[a-z][a-z0-9_]{1,39}$'),
    title varchar(120) NOT NULL CHECK (length(btrim(title)) > 0),
    show_logo boolean NOT NULL DEFAULT true,
    show_tax_identity boolean NOT NULL DEFAULT true,
    footer varchar(500),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, document_type)
);

ALTER TABLE company_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY company_settings_company_isolation ON company_settings
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE company_settings_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_settings_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY company_settings_versions_company_isolation ON company_settings_versions
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE branch_tax_units ENABLE ROW LEVEL SECURITY;
ALTER TABLE branch_tax_units FORCE ROW LEVEL SECURITY;
CREATE POLICY branch_tax_units_company_isolation ON branch_tax_units
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE document_number_series ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_number_series FORCE ROW LEVEL SECURITY;
CREATE POLICY document_number_series_company_isolation ON document_number_series
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE document_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_templates FORCE ROW LEVEL SECURITY;
CREATE POLICY document_templates_company_isolation ON document_templates
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

-- D24: the fiscal-year start changes only before the calendar is locked, and
-- a locked calendar stays locked.
CREATE FUNCTION didban_check_fiscal_calendar() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.fiscal_calendar_locked AND NOT NEW.fiscal_calendar_locked THEN
        RAISE EXCEPTION 'fiscal calendar cannot be unlocked'
            USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.fiscal_calendar_locked
        AND NEW.fiscal_year_start_month <> OLD.fiscal_year_start_month THEN
        RAISE EXCEPTION 'fiscal year start is locked'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER company_settings_fiscal_guard
    BEFORE UPDATE ON company_settings
    FOR EACH ROW EXECUTE FUNCTION didban_check_fiscal_calendar();

-- D24: a series' settings change only before its first number in that fiscal
-- year, its identity never changes, and issued numbers never decrease.
CREATE FUNCTION didban_check_number_series() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.company_id <> OLD.company_id
        OR NEW.document_type <> OLD.document_type
        OR NEW.fiscal_year <> OLD.fiscal_year THEN
        RAISE EXCEPTION 'series identity cannot change'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.last_number < OLD.last_number THEN
        RAISE EXCEPTION 'document numbers cannot be reused'
            USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.last_number > 0 AND (NEW.prefix <> OLD.prefix OR NEW.digits <> OLD.digits) THEN
        RAISE EXCEPTION 'numbering already issued for this fiscal year'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER document_number_series_guard
    BEFORE UPDATE ON document_number_series
    FOR EACH ROW EXECUTE FUNCTION didban_check_number_series();
