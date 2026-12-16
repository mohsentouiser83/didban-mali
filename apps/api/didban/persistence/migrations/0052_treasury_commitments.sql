CREATE TABLE treasury_commitments (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    kind varchar(24) NOT NULL CHECK (kind IN ('loan', 'guarantee_given', 'guarantee_received')),
    counterparty_id uuid NOT NULL,
    counterparty_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    bank_account_id uuid,
    bank_kind varchar(20) GENERATED ALWAYS AS ('bank_account'::varchar) STORED,
    branch_id uuid,
    loan_class varchar(10),
    document_date date NOT NULL,
    maturity_date date NOT NULL CHECK (maturity_date >= document_date),
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    request_key varchar(200) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest varchar(64) NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, request_key),
    UNIQUE (company_id, kind, counterparty_id, reference),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches(company_id, id),
    FOREIGN KEY (company_id, counterparty_id, counterparty_kind)
        REFERENCES master_data_records(company_id, id, kind),
    FOREIGN KEY (company_id, bank_account_id, bank_kind)
        REFERENCES master_data_records(company_id, id, kind),
    CHECK (
        (kind = 'loan' AND bank_account_id IS NOT NULL AND loan_class IS NOT NULL
            AND loan_class IN ('short_term', 'long_term'))
        OR (kind <> 'loan' AND loan_class IS NULL AND bank_account_id IS NULL)
    )
);
CREATE INDEX treasury_commitments_maturity ON treasury_commitments(company_id, maturity_date, id);

CREATE TABLE treasury_loan_installments (
    company_id uuid NOT NULL,
    commitment_id uuid NOT NULL,
    position integer NOT NULL CHECK (position >= 1),
    due_date date NOT NULL,
    principal_irr numeric NOT NULL CHECK (principal_irr >= 0 AND scale(principal_irr) = 0),
    interest_irr numeric NOT NULL CHECK (interest_irr >= 0 AND scale(interest_irr) = 0),
    penalty_irr numeric NOT NULL CHECK (penalty_irr >= 0 AND scale(penalty_irr) = 0),
    CHECK (principal_irr + interest_irr + penalty_irr > 0),
    PRIMARY KEY (company_id, commitment_id, position),
    FOREIGN KEY (company_id, commitment_id) REFERENCES treasury_commitments(company_id, id)
);

ALTER TABLE treasury_commitments ENABLE ROW LEVEL SECURITY;
ALTER TABLE treasury_commitments FORCE ROW LEVEL SECURITY;
ALTER TABLE treasury_loan_installments ENABLE ROW LEVEL SECURITY;
ALTER TABLE treasury_loan_installments FORCE ROW LEVEL SECURITY;
CREATE POLICY treasury_commitment_scope ON treasury_commitments
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());
CREATE POLICY treasury_loan_installment_scope ON treasury_loan_installments
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE treasury_documents DROP CONSTRAINT treasury_documents_kind_check;
ALTER TABLE treasury_documents ADD CONSTRAINT treasury_documents_kind_check CHECK (kind IN (
    'cash_count', 'bank_fee', 'petty_funding', 'petty_expense', 'petty_return',
    'channel_payout', 'channel_shortage', 'channel_overage', 'check_presentment', 'check_clearance',
    'loan_draw', 'loan_payment', 'guarantee_record', 'guarantee_release'
));
CREATE INDEX treasury_documents_commitment
    ON treasury_documents(company_id, scope_id, kind)
    WHERE kind IN ('loan_draw', 'loan_payment', 'guarantee_record', 'guarantee_release');

CREATE FUNCTION didban_guard_commitment_document() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    source treasury_documents%ROWTYPE;
    commitment treasury_commitments%ROWTYPE;
    prerequisite_date date;
    repeated boolean;
    installment treasury_loan_installments%ROWTYPE;
    spent_principal numeric;
    spent_interest numeric;
    spent_penalty numeric;
BEGIN
    SELECT * INTO source FROM treasury_documents
    WHERE company_id = NEW.company_id AND id = NEW.treasury_document_id
      AND kind IN ('loan_draw', 'loan_payment', 'guarantee_record', 'guarantee_release');
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.treasury.commitment:' || NEW.company_id::text || ':' || source.scope_id::text, 0
    ));
    SELECT * INTO commitment FROM treasury_commitments
    WHERE company_id = NEW.company_id AND id = source.scope_id;
    IF NOT FOUND OR source.branch_id IS DISTINCT FROM commitment.branch_id
        OR source.document_date < commitment.document_date
        OR (source.kind IN ('loan_draw', 'loan_payment')) <> (commitment.kind = 'loan')
        OR (source.kind <> 'loan_payment'
            AND (source.payload->>'amount_irr')::numeric IS DISTINCT FROM commitment.amount_irr)
    THEN
        RAISE EXCEPTION 'treasury document must match its commitment'
            USING ERRCODE = 'check_violation';
    END IF;
    WITH active AS (
        SELECT document.kind, document.document_date, document.payload
        FROM treasury_documents AS document
        JOIN journals AS journal
          ON journal.company_id = document.company_id AND journal.treasury_document_id = document.id
        WHERE document.company_id = source.company_id AND document.scope_id = source.scope_id
          AND journal.posted_at IS NOT NULL AND journal.id <> NEW.id
          AND NOT EXISTS (
              SELECT 1 FROM journals AS reversal
              WHERE reversal.company_id = journal.company_id AND reversal.reverses_id = journal.id
                AND reversal.posted_at IS NOT NULL
          )
    ) SELECT max(document_date) FILTER (WHERE kind = CASE source.kind
                    WHEN 'loan_payment' THEN 'loan_draw' ELSE 'guarantee_record' END),
             coalesce(bool_or(kind = source.kind), false),
             coalesce(sum((payload->>'principal_irr')::numeric)
                FILTER (WHERE kind = 'loan_payment'
                     AND payload->>'installment_position' = source.payload->>'installment_position'), 0),
             coalesce(sum((payload->>'interest_irr')::numeric)
                FILTER (WHERE kind = 'loan_payment'
                     AND payload->>'installment_position' = source.payload->>'installment_position'), 0),
             coalesce(sum((payload->>'penalty_irr')::numeric)
                FILTER (WHERE kind = 'loan_payment'
                     AND payload->>'installment_position' = source.payload->>'installment_position'), 0)
     INTO prerequisite_date, repeated, spent_principal, spent_interest, spent_penalty FROM active;
    IF (source.kind <> 'loan_payment' AND repeated)
        OR (source.kind IN ('loan_payment', 'guarantee_release')
            AND (prerequisite_date IS NULL OR source.document_date < prerequisite_date))
    THEN
        RAISE EXCEPTION 'treasury commitment effects require their earlier stage'
            USING ERRCODE = 'check_violation';
    END IF;
    IF source.kind = 'loan_payment' THEN
        SELECT * INTO installment FROM treasury_loan_installments
        WHERE company_id = source.company_id AND commitment_id = source.scope_id
          AND position = (source.payload->>'installment_position')::integer;
        IF NOT FOUND
            OR spent_principal + (source.payload->>'principal_irr')::numeric > installment.principal_irr
            OR spent_interest + (source.payload->>'interest_irr')::numeric > installment.interest_irr
            OR spent_penalty + (source.payload->>'penalty_irr')::numeric > installment.penalty_irr
        THEN
            RAISE EXCEPTION 'loan payment exceeds an installment component'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_guard_commitment_document
    BEFORE UPDATE ON journals FOR EACH ROW
    WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL AND NEW.treasury_document_id IS NOT NULL)
    EXECUTE FUNCTION didban_guard_commitment_document();
