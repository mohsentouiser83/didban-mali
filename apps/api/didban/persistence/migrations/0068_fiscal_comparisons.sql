CREATE TABLE fiscal_invoice_comparisons (
    company_id uuid NOT NULL REFERENCES companies (id),
    id uuid NOT NULL,
    direction varchar(8) NOT NULL CHECK (direction IN ('purchase', 'sale')),
    branch_id uuid,
    fiscal_id varchar(22) NOT NULL CHECK (fiscal_id ~ '^[A-Z0-9]{22}$'),
    subject varchar(12) NOT NULL CHECK (subject IN ('original', 'correction', 'cancellation', 'return')),
    reference_fiscal_id varchar(22) CHECK (reference_fiscal_id ~ '^[A-Z0-9]{22}$' AND reference_fiscal_id <> fiscal_id),
    source_sha256 char(64) NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    source_row integer NOT NULL CHECK (source_row > 0),
    version integer NOT NULL,
    supersedes_id uuid,
    request_digest char(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    observed jsonb NOT NULL,
    invoice_id uuid,
    journal_id uuid,
    journal_version integer,
    snapshot jsonb NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, id),
    UNIQUE (company_id, source_sha256, source_row, version),
    UNIQUE (company_id, supersedes_id),
    FOREIGN KEY (company_id, supersedes_id) REFERENCES fiscal_invoice_comparisons (company_id, id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, invoice_id) REFERENCES trade_documents (company_id, id),
    FOREIGN KEY (company_id, journal_id, journal_version)
        REFERENCES journal_versions (company_id, journal_id, version) MATCH SIMPLE,
    CHECK ((subject = 'original') = (reference_fiscal_id IS NULL)),
    CHECK (num_nonnulls(invoice_id, journal_id, journal_version) IN (0, 3)),
    CHECK (invoice_id IS NULL OR subject = 'original'),
    CHECK (
        (version = 1 AND supersedes_id IS NULL)
        OR (version = 2 AND supersedes_id IS NOT NULL AND invoice_id IS NOT NULL)
    )
);

CREATE INDEX fiscal_invoice_comparisons_fiscal_id
    ON fiscal_invoice_comparisons (company_id, fiscal_id);
CREATE INDEX fiscal_invoice_comparisons_invoice
    ON fiscal_invoice_comparisons (company_id, invoice_id) WHERE invoice_id IS NOT NULL;
CREATE INDEX fiscal_invoice_comparisons_register
    ON fiscal_invoice_comparisons (company_id, direction, created_at DESC, id);

ALTER TABLE fiscal_invoice_comparisons ENABLE ROW LEVEL SECURITY;
ALTER TABLE fiscal_invoice_comparisons FORCE ROW LEVEL SECURITY;
CREATE POLICY fiscal_invoice_comparisons_company ON fiscal_invoice_comparisons
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

CREATE FUNCTION didban_guard_fiscal_invoice_comparison() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.supersedes_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM fiscal_invoice_comparisons AS earlier
        WHERE earlier.company_id = NEW.company_id AND earlier.id = NEW.supersedes_id
          AND earlier.version = 1 AND earlier.invoice_id IS NULL
          AND earlier.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND earlier.direction = NEW.direction AND earlier.fiscal_id = NEW.fiscal_id
          AND earlier.subject = NEW.subject AND earlier.observed = NEW.observed
          AND earlier.source_sha256 = NEW.source_sha256 AND earlier.source_row = NEW.source_row
    ) THEN
        RAISE EXCEPTION 'a fiscal comparison link must preserve its source observation'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.invoice_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM journals AS journal
        JOIN journal_versions AS revision
          ON revision.company_id = journal.company_id AND revision.journal_id = journal.id
         AND revision.version = journal.current_version
        WHERE journal.company_id = NEW.company_id AND journal.id = NEW.journal_id
          AND journal.posted_at IS NOT NULL AND revision.version = NEW.journal_version
          AND revision.branch_id IS NOT DISTINCT FROM NEW.branch_id
          AND ((NEW.direction = 'purchase' AND journal.purchase_invoice_id = NEW.invoice_id) OR
               (NEW.direction = 'sale' AND journal.sales_invoice_id = NEW.invoice_id))
    ) THEN
        RAISE EXCEPTION 'fiscal comparison requires the posted version of its commercial invoice'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER fiscal_invoice_comparisons_guard BEFORE INSERT ON fiscal_invoice_comparisons
    FOR EACH ROW EXECUTE FUNCTION didban_guard_fiscal_invoice_comparison();
