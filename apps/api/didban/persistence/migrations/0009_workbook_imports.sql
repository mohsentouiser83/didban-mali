CREATE TABLE workbook_imports (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    kind varchar(40) NOT NULL,
    mode varchar(10) NOT NULL CHECK (mode IN ('standard', 'external')),
    filename varchar(160) NOT NULL,
    storage_key varchar(160) NOT NULL,
    sha256 varchar(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    size_bytes integer NOT NULL CHECK (size_bytes > 0),
    requested_by uuid NOT NULL REFERENCES users(id),
    current_version integer NOT NULL CHECK (current_version > 0),
    confirmed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, kind, mode, sha256, requested_by)
);

CREATE UNIQUE INDEX workbook_imports_confirmed_source
    ON workbook_imports (company_id, kind, sha256) WHERE confirmed_at IS NOT NULL;

CREATE TABLE workbook_import_versions (
    company_id uuid NOT NULL,
    import_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    status varchar(20) NOT NULL CHECK (
        status IN ('processing', 'needs_mapping', 'ready', 'failed', 'confirmed')
    ),
    snapshot jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, import_id, version),
    FOREIGN KEY (company_id, import_id) REFERENCES workbook_imports(company_id, id)
);

ALTER TABLE workbook_imports
    ADD FOREIGN KEY (company_id, id, current_version)
    REFERENCES workbook_import_versions (company_id, import_id, version)
    DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE journals ADD CONSTRAINT journals_workbook_source
    FOREIGN KEY (company_id, source_id) REFERENCES workbook_imports (company_id, id);

ALTER TABLE workbook_imports ENABLE ROW LEVEL SECURITY;
ALTER TABLE workbook_imports FORCE ROW LEVEL SECURITY;
CREATE POLICY workbook_imports_company_scope ON workbook_imports
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());

ALTER TABLE workbook_import_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE workbook_import_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY workbook_import_versions_company_scope ON workbook_import_versions
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
