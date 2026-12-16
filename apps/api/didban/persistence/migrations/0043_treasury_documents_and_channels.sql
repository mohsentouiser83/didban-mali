CREATE TABLE treasury_documents (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    kind varchar(24) NOT NULL CHECK (kind IN (
        'cash_count', 'bank_fee', 'petty_funding', 'petty_expense', 'petty_return',
        'channel_payout', 'channel_shortage', 'channel_overage'
    )),
    scope_id uuid NOT NULL,
    branch_id uuid,
    document_date date NOT NULL,
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    payload jsonb NOT NULL,
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest varchar(64) NOT NULL CHECK (request_digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, id, scope_id),
    UNIQUE (company_id, request_key),
    UNIQUE (company_id, kind, scope_id, reference),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id)
);

ALTER TABLE journals ADD COLUMN treasury_document_id uuid;
ALTER TABLE journals ADD FOREIGN KEY (company_id, treasury_document_id)
    REFERENCES treasury_documents(company_id, id);
ALTER TABLE journals ADD UNIQUE (company_id, treasury_document_id);
ALTER TABLE journals ADD CHECK (
    treasury_document_id IS NULL OR (
        kind = 'manual' AND request_key = 'system:treasury:document:' || treasury_document_id::text
        AND num_nonnulls(
            source_id, purchase_receipt_id, purchase_invoice_id, purchase_cost_id,
            sales_dispatch_id, sales_invoice_id, settlement_id, stocktake_id,
            treasury_dispatch_id, treasury_receipt_id, template_origin_id, reverses_id, replaces_id
        ) = 0
    )
);

CREATE TABLE treasury_channels (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    kind varchar(10) NOT NULL CHECK (kind IN ('pos', 'gateway')),
    code varchar(40) NOT NULL CHECK (length(btrim(code)) > 0),
    name varchar(120) NOT NULL CHECK (length(btrim(name)) > 0),
    branch_id uuid,
    clearing_account_id uuid NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, kind, code),
    UNIQUE (company_id, clearing_account_id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, clearing_account_id) REFERENCES chart_accounts(company_id, id)
);

CREATE TABLE treasury_channel_receipts (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    channel_id uuid NOT NULL,
    journal_id uuid NOT NULL,
    journal_version integer NOT NULL CHECK (journal_version >= 1),
    journal_position integer NOT NULL CHECK (journal_position >= 1),
    receipt_date date NOT NULL,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e26 AND scale(amount_irr) = 0),
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id, channel_id),
    UNIQUE (company_id, channel_id, reference),
    UNIQUE (company_id, journal_id, journal_version, journal_position),
    FOREIGN KEY (company_id, channel_id) REFERENCES treasury_channels(company_id, id),
    FOREIGN KEY (company_id, journal_id, journal_version)
        REFERENCES journal_versions(company_id, journal_id, version)
);

CREATE TABLE treasury_payout_allocations (
    company_id uuid NOT NULL,
    document_id uuid NOT NULL,
    receipt_id uuid NOT NULL,
    channel_id uuid NOT NULL,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e26 AND scale(amount_irr) = 0),
    PRIMARY KEY (company_id, document_id, receipt_id),
    FOREIGN KEY (company_id, document_id, channel_id)
        REFERENCES treasury_documents(company_id, id, scope_id),
    FOREIGN KEY (company_id, receipt_id, channel_id)
        REFERENCES treasury_channel_receipts(company_id, id, channel_id)
);
CREATE INDEX treasury_payout_allocations_receipt ON treasury_payout_allocations(company_id, receipt_id);

DO $$
DECLARE
    target text;
BEGIN
    FOREACH target IN ARRAY ARRAY[
        'treasury_documents', 'treasury_channels', 'treasury_channel_receipts',
        'treasury_payout_allocations'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', target);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', target);
        EXECUTE format(
            'CREATE POLICY %I ON %I USING (company_id = didban_current_company()) '
            'WITH CHECK (company_id = didban_current_company())',
            target || '_company_scope', target
        );
    END LOOP;
END;
$$;

CREATE FUNCTION didban_guard_treasury_document_post() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    document treasury_documents%ROWTYPE;
    revision journal_versions%ROWTYPE;
    allocated numeric;
BEGIN
    SELECT * INTO document FROM treasury_documents
    WHERE company_id = NEW.company_id AND id = NEW.treasury_document_id;
    SELECT * INTO revision FROM journal_versions
    WHERE company_id = NEW.company_id AND journal_id = NEW.id AND version = NEW.current_version;
    IF revision.document_date <> document.document_date
        OR revision.branch_id IS DISTINCT FROM document.branch_id THEN
        RAISE EXCEPTION 'treasury document journal must match its source date and branch'
            USING ERRCODE = 'check_violation';
    END IF;
    IF document.kind IN ('channel_payout', 'channel_shortage') THEN
        SELECT coalesce(sum(amount_irr), 0) INTO allocated FROM treasury_payout_allocations
        WHERE company_id = NEW.company_id AND document_id = document.id;
        IF allocated IS DISTINCT FROM (
            (document.payload->>'amount_irr')::numeric
            + coalesce((document.payload->>'fee_irr')::numeric, 0)
        ) THEN
            RAISE EXCEPTION 'channel payout requires the exact amount allocated to channel receipts'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER journals_guard_treasury_document_post
    AFTER UPDATE ON journals DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW WHEN (
        OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.treasury_document_id IS NOT NULL
    ) EXECUTE FUNCTION didban_guard_treasury_document_post();
