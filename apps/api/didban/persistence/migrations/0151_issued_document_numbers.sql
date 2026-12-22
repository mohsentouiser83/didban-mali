CREATE TABLE issued_document_numbers (
    company_id uuid NOT NULL REFERENCES companies (id),
    document_type varchar(40) NOT NULL,
    source_id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    sequence bigint NOT NULL CHECK (sequence > 0),
    number varchar(30) NOT NULL,
    issued_by uuid NOT NULL REFERENCES users (id),
    issued_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, document_type, source_id),
    UNIQUE (company_id, fiscal_year, number),
    UNIQUE (company_id, document_type, fiscal_year, sequence),
    FOREIGN KEY (company_id, document_type, fiscal_year)
        REFERENCES document_number_series (company_id, document_type, fiscal_year)
);
ALTER TABLE issued_document_numbers ENABLE ROW LEVEL SECURITY;
ALTER TABLE issued_document_numbers FORCE ROW LEVEL SECURITY;
CREATE POLICY issued_document_numbers_company_isolation ON issued_document_numbers
    USING (company_id = didban_current_company())
    WITH CHECK (company_id = didban_current_company());
CREATE FUNCTION didban_protect_issued_document_number() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'issued document numbers are immutable' USING ERRCODE = 'check_violation';
END;
$$;
CREATE TRIGGER issued_document_numbers_immutable BEFORE UPDATE OR DELETE ON issued_document_numbers
    FOR EACH ROW EXECUTE FUNCTION didban_protect_issued_document_number();
