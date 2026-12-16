ALTER TABLE bank_statement_lines
    ADD COLUMN source_workbook_id uuid,
    ADD COLUMN source_workbook_version integer,
    ADD COLUMN source_row integer,
    ADD CONSTRAINT bank_statement_workbook_source
        FOREIGN KEY (company_id, source_workbook_id, source_workbook_version)
        REFERENCES workbook_import_versions (company_id, import_id, version),
    ADD CONSTRAINT bank_statement_workbook_source_complete CHECK (
        num_nonnulls(source_workbook_id, source_workbook_version, source_row) = 0
        OR (
            num_nonnulls(source_workbook_id, source_workbook_version, source_row) = 3
            AND source_row >= 2
        )
    );

CREATE UNIQUE INDEX bank_statement_workbook_row
    ON bank_statement_lines (company_id, source_workbook_id, source_row)
    WHERE source_workbook_id IS NOT NULL;

CREATE INDEX journal_versions_reconciliation_date
    ON journal_versions (company_id, document_date);
