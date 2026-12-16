CREATE TABLE treasury_checkbooks (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    bank_account_id uuid NOT NULL,
    bank_account_kind varchar(20) GENERATED ALWAYS AS ('bank_account'::varchar) STORED,
    branch_id uuid,
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    first_leaf bigint NOT NULL CHECK (first_leaf > 0),
    last_leaf bigint NOT NULL CHECK (last_leaf >= first_leaf),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, bank_account_id, reference),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, bank_account_id, bank_account_kind)
        REFERENCES master_data_records(company_id, id, kind)
);

CREATE TABLE treasury_checks (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    branch_id uuid,
    counterparty_id uuid NOT NULL,
    counterparty_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    checkbook_id uuid,
    leaf_number bigint,
    replaces_check_id uuid,
    direction varchar(8) NOT NULL CHECK (direction IN ('receipt', 'payment')),
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    instrument_date date NOT NULL,
    due_date date NOT NULL CHECK (due_date >= instrument_date),
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest varchar(64) NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, request_key),
    UNIQUE (company_id, direction, reference),
    UNIQUE (company_id, checkbook_id, leaf_number),
    UNIQUE (company_id, replaces_check_id),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, counterparty_id, counterparty_kind)
        REFERENCES master_data_records(company_id, id, kind),
    FOREIGN KEY (company_id, checkbook_id) REFERENCES treasury_checkbooks(company_id, id),
    FOREIGN KEY (company_id, replaces_check_id) REFERENCES treasury_checks(company_id, id),
    CHECK (
        (direction = 'receipt' AND checkbook_id IS NULL AND leaf_number IS NULL)
        OR (direction = 'payment' AND checkbook_id IS NOT NULL AND leaf_number > 0
            AND leaf_number IS NOT NULL)
    )
);
CREATE INDEX treasury_checks_due ON treasury_checks(company_id, due_date, id);

CREATE TABLE treasury_check_cancellations (
    company_id uuid NOT NULL,
    check_id uuid NOT NULL,
    reason varchar(240) NOT NULL CHECK (length(btrim(reason)) > 0),
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, check_id),
    FOREIGN KEY (company_id, check_id) REFERENCES treasury_checks(company_id, id)
);

DO $$
DECLARE target text;
BEGIN
    FOREACH target IN ARRAY ARRAY[
        'treasury_checkbooks', 'treasury_checks', 'treasury_check_cancellations'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', target);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', target);
        EXECUTE format(
            'CREATE POLICY %I ON %I USING (company_id = didban_current_company()) '
            'WITH CHECK (company_id = didban_current_company())', target || '_company_scope', target
        );
    END LOOP;
END;
$$;

ALTER TABLE settlements DROP CONSTRAINT settlements_instrument_kind_check;
ALTER TABLE settlements
    ADD COLUMN treasury_check_id uuid GENERATED ALWAYS AS (
        CASE WHEN instrument_kind = 'check' THEN instrument_id END
    ) STORED,
    ADD CONSTRAINT settlements_instrument_kind_check CHECK (
        instrument_kind IN ('cash_box', 'bank_account', 'check')
        OR (instrument_kind = 'payment_channel' AND direction = 'receipt')
    ),
    ADD FOREIGN KEY (company_id, treasury_check_id) REFERENCES treasury_checks(company_id, id);
CREATE INDEX settlements_treasury_check ON settlements(company_id, treasury_check_id)
    WHERE treasury_check_id IS NOT NULL;

ALTER TABLE treasury_documents DROP CONSTRAINT treasury_documents_kind_check;
ALTER TABLE treasury_documents ADD CONSTRAINT treasury_documents_kind_check CHECK (kind IN (
    'cash_count', 'bank_fee', 'petty_funding', 'petty_expense', 'petty_return',
    'channel_payout', 'channel_shortage', 'channel_overage', 'check_presentment', 'check_clearance'
));
CREATE INDEX treasury_documents_check
    ON treasury_documents(company_id, scope_id, kind)
    WHERE kind IN ('check_presentment', 'check_clearance');

CREATE FUNCTION didban_guard_check_settlement() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source settlements%ROWTYPE;
    instrument treasury_checks%ROWTYPE;
BEGIN
    SELECT * INTO source FROM settlements
    WHERE company_id = NEW.company_id AND id = NEW.settlement_id;
    IF source.treasury_check_id IS NULL THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.treasury.check:' || NEW.company_id::text || ':' || source.treasury_check_id::text, 0
    ));
    SELECT * INTO instrument FROM treasury_checks
    WHERE company_id = NEW.company_id AND id = source.treasury_check_id;
    IF NOT FOUND OR source.direction <> instrument.direction
        OR source.counterparty_id <> instrument.counterparty_id
        OR source.branch_id IS DISTINCT FROM instrument.branch_id
        OR source.amount_irr <> instrument.amount_irr
        OR source.settlement_date < instrument.instrument_date
        OR coalesce(source.currency_code, 'IRR') <> 'IRR'
        OR EXISTS (
            SELECT 1 FROM treasury_check_cancellations
            WHERE company_id = NEW.company_id AND check_id = instrument.id
        )
        OR EXISTS (
            SELECT 1 FROM settlement_postings AS prior
            JOIN settlements AS settled
              ON settled.company_id = prior.company_id AND settled.id = prior.settlement_id
            WHERE settled.company_id = NEW.company_id AND settled.treasury_check_id = instrument.id
        )
    THEN
        RAISE EXCEPTION 'check settlement requires one unused check and its exact obligation'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER settlement_postings_check_guard
    BEFORE INSERT ON settlement_postings FOR EACH ROW EXECUTE FUNCTION didban_guard_check_settlement();

CREATE OR REPLACE FUNCTION didban_guard_settlement_reversal() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    original settlements%ROWTYPE;
    original_version integer;
    reversal_date date;
    target uuid;
BEGIN
    SELECT settled.* INTO original
    FROM journals AS entry
    JOIN settlements AS settled
      ON settled.company_id = entry.company_id AND settled.id = entry.settlement_id
    WHERE entry.company_id = NEW.company_id AND entry.id = NEW.reverses_id;
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;
    IF original.instrument_kind NOT IN ('cash_box', 'check')
        OR coalesce(original.currency_code, 'IRR') <> 'IRR'
        OR NEW.request_key NOT LIKE 'system:settlement:reverse:' || NEW.reverses_id::text || ':%'
    THEN
        RAISE EXCEPTION 'use the dedicated reversal for a rial cash-box or check settlement'
            USING ERRCODE = 'check_violation';
    END IF;
    IF original.treasury_check_id IS NOT NULL THEN
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.treasury.check:' || original.company_id::text || ':'
            || original.treasury_check_id::text, 0
        ));
        IF EXISTS (
            SELECT 1 FROM treasury_documents AS document
            JOIN journals AS bank_stage
              ON bank_stage.company_id = document.company_id
              AND bank_stage.treasury_document_id = document.id AND bank_stage.posted_at IS NOT NULL
            WHERE document.company_id = original.company_id
              AND document.scope_id = original.treasury_check_id
              AND document.kind IN ('check_presentment', 'check_clearance')
              AND NOT EXISTS (
                  SELECT 1 FROM journals AS reversal
                  WHERE reversal.company_id = bank_stage.company_id
                    AND reversal.reverses_id = bank_stage.id AND reversal.posted_at IS NOT NULL
              )
        ) THEN
            RAISE EXCEPTION 'a check return requires reversal of its bank stages'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    SELECT entry.current_version INTO original_version
    FROM journals AS entry
    JOIN settlement_postings AS posting
      ON posting.company_id = entry.company_id AND posting.journal_id = entry.id
    WHERE entry.company_id = NEW.company_id AND entry.id = NEW.reverses_id
      AND entry.posted_at IS NOT NULL;
    SELECT revision.document_date INTO reversal_date
    FROM journal_versions AS revision
    WHERE revision.company_id = NEW.company_id AND revision.journal_id = NEW.id
      AND revision.version = NEW.current_version
      AND revision.branch_id IS NOT DISTINCT FROM original.branch_id
      AND revision.correction_reason IS NOT NULL;
    IF original_version IS NULL OR reversal_date IS NULL OR reversal_date < original.settlement_date
    THEN
        RAISE EXCEPTION 'settlement reversal requires the posted original and a valid date'
            USING ERRCODE = 'check_violation';
    END IF;

    FOR target IN
        SELECT coalesce(sales_invoice_id, purchase_invoice_id) AS invoice_id
        FROM settlement_allocations
        WHERE company_id = original.company_id AND settlement_id = original.id
        ORDER BY invoice_id
    LOOP
        PERFORM pg_advisory_xact_lock(hashtextextended(
            'didban.settlement.invoice:' || original.company_id::text || ':' || target::text, 0
        ));
        IF EXISTS (
            SELECT 1 FROM trade_returns
            WHERE company_id = original.company_id AND status = 'posted'
              AND (source_invoice_id = target OR source_purchase_invoice_id = target)
              AND document_date >= original.settlement_date
        ) THEN
            RAISE EXCEPTION 'a posted return depends on the original settlement'
                USING ERRCODE = 'check_violation';
        END IF;
    END LOOP;

    IF EXISTS (
        WITH expected AS (
            SELECT position, account_id, CASE side WHEN 'debit' THEN 'credit' ELSE 'debit' END AS side,
                   amount_irr, detail1_id, detail2_id, project_id, cost_center_id, sales_channel_id
            FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.reverses_id
              AND version = original_version AND NOT is_replacement
        ), actual AS (
            SELECT position, account_id, side, amount_irr, detail1_id, detail2_id,
                   project_id, cost_center_id, sales_channel_id
            FROM journal_lines
            WHERE company_id = NEW.company_id AND journal_id = NEW.id
              AND version = NEW.current_version AND NOT is_replacement
        )
        (SELECT * FROM expected EXCEPT ALL SELECT * FROM actual)
        UNION ALL
        (SELECT * FROM actual EXCEPT ALL SELECT * FROM expected)
    ) OR EXISTS (
        SELECT 1 FROM journal_lines
        WHERE company_id = NEW.company_id AND journal_id = NEW.id
          AND version = NEW.current_version AND is_replacement
    ) THEN
        RAISE EXCEPTION 'settlement reversal must exactly offset the original journal'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION didban_guard_check_bank_stage() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source treasury_documents%ROWTYPE;
    instrument treasury_checks%ROWTYPE;
    settled_on date;
    presented_on date;
    presented_bank text;
    cleared boolean;
BEGIN
    SELECT * INTO source FROM treasury_documents
    WHERE company_id = NEW.company_id AND id = NEW.treasury_document_id
      AND kind IN ('check_presentment', 'check_clearance');
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.treasury.check:' || NEW.company_id::text || ':' || source.scope_id::text, 0
    ));
    SELECT * INTO instrument FROM treasury_checks
    WHERE company_id = NEW.company_id AND id = source.scope_id;
    SELECT settlement.settlement_date INTO settled_on FROM settlements AS settlement
    JOIN settlement_postings AS posting
      ON posting.company_id = settlement.company_id AND posting.settlement_id = settlement.id
    WHERE settlement.company_id = NEW.company_id AND settlement.treasury_check_id = source.scope_id
      AND NOT EXISTS (
          SELECT 1 FROM journals AS reversal
          WHERE reversal.company_id = posting.company_id AND reversal.reverses_id = posting.journal_id
            AND reversal.posted_at IS NOT NULL
      );
    SELECT max(document.document_date) FILTER (WHERE document.kind = 'check_presentment'),
           max(document.payload->>'instrument_id') FILTER (WHERE document.kind = 'check_presentment'),
           coalesce(bool_or(document.kind = 'check_clearance'), false)
    INTO presented_on, presented_bank, cleared
    FROM treasury_documents AS document
    JOIN journals AS entry
      ON entry.company_id = document.company_id AND entry.treasury_document_id = document.id
    WHERE document.company_id = NEW.company_id AND document.scope_id = source.scope_id
      AND document.kind IN ('check_presentment', 'check_clearance') AND entry.posted_at IS NOT NULL
      AND NOT EXISTS (
          SELECT 1 FROM journals AS reversal
          WHERE reversal.company_id = entry.company_id AND reversal.reverses_id = entry.id
            AND reversal.posted_at IS NOT NULL
      );
    IF settled_on IS NULL OR source.document_date < settled_on OR cleared
        OR source.branch_id IS DISTINCT FROM instrument.branch_id
        OR (source.payload->>'amount_irr')::numeric IS DISTINCT FROM instrument.amount_irr
        OR (source.kind = 'check_presentment' AND (
            instrument.direction <> 'receipt' OR presented_on IS NOT NULL
        ))
        OR (presented_on IS NOT NULL AND (
            source.document_date < presented_on
            OR source.payload->>'instrument_id' IS DISTINCT FROM presented_bank
        ))
        OR (instrument.direction = 'payment' AND NOT EXISTS (
            SELECT 1 FROM treasury_checkbooks AS book
            WHERE book.company_id = instrument.company_id AND book.id = instrument.checkbook_id
              AND book.bank_account_id::text = source.payload->>'instrument_id'
        ))
    THEN
        RAISE EXCEPTION 'bank stage requires effective check evidence and its exact workflow'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_guard_check_bank_stage
    BEFORE UPDATE ON journals FOR EACH ROW
    WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.treasury_document_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_check_bank_stage();
