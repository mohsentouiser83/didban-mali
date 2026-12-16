-- D04: register confirmed employee payments independently of payroll accrual.
CREATE TABLE payroll_payments (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies(id),
    slip_id uuid NOT NULL,
    instrument_id uuid NOT NULL,
    instrument_kind varchar(20) NOT NULL CHECK (instrument_kind IN ('cash_box', 'bank_account')),
    payment_date date NOT NULL,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    reference varchar(120) NOT NULL CHECK (length(btrim(reference)) > 0),
    evidence varchar(240) NOT NULL CHECK (length(btrim(evidence)) > 0),
    request_key varchar(160) NOT NULL CHECK (length(btrim(request_key)) > 0),
    request_digest char(64) NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, slip_id, request_key),
    FOREIGN KEY (company_id, slip_id) REFERENCES payroll_slips(company_id, id),
    FOREIGN KEY (company_id, instrument_id, instrument_kind)
        REFERENCES master_data_records(company_id, id, kind)
);

ALTER TABLE payroll_payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE payroll_payments FORCE ROW LEVEL SECURITY;
CREATE POLICY payroll_payments_company ON payroll_payments
    USING (company_id = didban_current_company()) WITH CHECK (company_id = didban_current_company());

ALTER TABLE journals ADD COLUMN payroll_payment_id uuid;
ALTER TABLE journals ADD CONSTRAINT journals_payroll_payment_source
    FOREIGN KEY (company_id, payroll_payment_id) REFERENCES payroll_payments(company_id, id);
ALTER TABLE journals ADD CONSTRAINT journals_one_per_payroll_payment UNIQUE (company_id, payroll_payment_id);
ALTER TABLE journals ADD CONSTRAINT journals_payroll_payment_request CHECK (
    payroll_payment_id IS NULL OR (
        kind = 'manual' AND request_key = 'system:payroll:payment:' || payroll_payment_id::text
        AND source_id IS NULL AND purchase_receipt_id IS NULL AND purchase_invoice_id IS NULL
        AND purchase_cost_id IS NULL AND stocktake_id IS NULL AND sales_dispatch_id IS NULL
        AND sales_invoice_id IS NULL AND sales_return_id IS NULL AND purchase_return_id IS NULL
        AND settlement_id IS NULL AND advance_application_id IS NULL AND treasury_dispatch_id IS NULL
        AND treasury_receipt_id IS NULL AND treasury_document_id IS NULL AND payroll_slip_id IS NULL
        AND reverses_id IS NULL AND replaces_id IS NULL
    )
);

CREATE FUNCTION didban_guard_payroll_payment() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    payment payroll_payments%ROWTYPE;
    employee uuid;
    total_due numeric;
    paid numeric;
BEGIN
    IF NEW.payroll_payment_id IS NULL THEN
        IF NEW.reverses_id IS NOT NULL AND EXISTS (
            SELECT 1 FROM journals AS prior
            WHERE prior.company_id = NEW.company_id AND prior.id = NEW.reverses_id
              AND prior.payroll_payment_id IS NOT NULL
        ) THEN
            RAISE EXCEPTION 'a payroll payment requires a dedicated correction'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    SELECT * INTO STRICT payment FROM payroll_payments
    WHERE company_id = NEW.company_id AND id = NEW.payroll_payment_id;
    SELECT employee_id INTO STRICT employee FROM payroll_slips
    WHERE company_id = NEW.company_id AND id = payment.slip_id;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'didban.payroll.employee:' || NEW.company_id::text || ':' || employee::text, 0
    ));

    SELECT (source.operation #>> '{amounts,net_irr}')::numeric INTO total_due
    FROM journals AS accrued
    JOIN journal_versions AS source
      ON source.company_id = accrued.company_id AND source.journal_id = accrued.id
      AND source.version = accrued.current_version
    JOIN journal_versions AS revision
      ON revision.company_id = NEW.company_id AND revision.journal_id = NEW.id
      AND revision.version = NEW.current_version
    WHERE accrued.company_id = NEW.company_id AND accrued.payroll_slip_id = payment.slip_id
      AND accrued.posted_at IS NOT NULL AND source.document_date <= payment.payment_date
      AND revision.is_confidential AND revision.branch_id IS NOT DISTINCT FROM source.branch_id
      AND revision.document_date = payment.payment_date
      AND revision.operation->>'payroll_payment_id' = payment.id::text;
    SELECT coalesce(sum(prior.amount_irr), 0) INTO paid
    FROM payroll_payments AS prior
    JOIN journals AS journal ON journal.company_id = prior.company_id
      AND journal.payroll_payment_id = prior.id AND journal.posted_at IS NOT NULL
    WHERE prior.company_id = NEW.company_id AND prior.slip_id = payment.slip_id;
    IF total_due IS NULL OR paid + payment.amount_irr > total_due THEN
        RAISE EXCEPTION 'payroll payment requires confidential evidence and sufficient accrued balance'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER journals_payroll_payment_guard BEFORE UPDATE ON journals
    FOR EACH ROW WHEN (OLD.posted_at IS NULL AND NEW.posted_at IS NOT NULL)
    EXECUTE FUNCTION didban_guard_payroll_payment();
