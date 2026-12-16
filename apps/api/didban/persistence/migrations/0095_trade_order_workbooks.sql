ALTER TABLE trade_orders
    ADD COLUMN workbook_import_id uuid,
    ADD COLUMN workbook_import_version integer,
    ADD COLUMN workbook_reference varchar(120),
    ADD FOREIGN KEY (company_id, workbook_import_id, workbook_import_version)
        REFERENCES workbook_import_versions (company_id, import_id, version),
    ADD CHECK (
        num_nonnulls(workbook_import_id, workbook_import_version, workbook_reference) IN (0, 3)
    );

CREATE UNIQUE INDEX trade_order_workbook_reference
    ON trade_orders (company_id, kind, branch_id, workbook_reference) NULLS NOT DISTINCT
    WHERE workbook_reference IS NOT NULL;
