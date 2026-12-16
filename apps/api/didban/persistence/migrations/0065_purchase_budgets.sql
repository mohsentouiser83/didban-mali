CREATE TABLE purchase_budgets (
    company_id uuid NOT NULL,
    id uuid NOT NULL,
    fiscal_year smallint NOT NULL,
    branch_id uuid,
    PRIMARY KEY (company_id, id),
    UNIQUE NULLS NOT DISTINCT (company_id, fiscal_year, branch_id),
    FOREIGN KEY (company_id, fiscal_year) REFERENCES fiscal_periods (company_id, fiscal_year),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id)
);

CREATE TABLE purchase_budget_versions (
    company_id uuid NOT NULL,
    budget_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    limit_irr numeric(24, 0) NOT NULL CHECK (limit_irr >= 0),
    overrun_policy varchar(20) NOT NULL CHECK (overrun_policy IN ('block', 'allow_exception')),
    evidence varchar(500) NOT NULL CHECK (length(btrim(evidence)) > 0),
    digest char(64) NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, budget_id, version),
    FOREIGN KEY (company_id, budget_id) REFERENCES purchase_budgets (company_id, id)
);

CREATE TABLE purchase_budget_approvals (
    company_id uuid NOT NULL,
    budget_id uuid NOT NULL,
    version integer NOT NULL,
    approved_by uuid NOT NULL REFERENCES users (id),
    approved_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, budget_id, version),
    FOREIGN KEY (company_id, budget_id, version)
        REFERENCES purchase_budget_versions (company_id, budget_id, version)
);

CREATE TABLE purchase_budget_order_decisions (
    company_id uuid NOT NULL,
    order_id uuid NOT NULL,
    budget_id uuid NOT NULL,
    budget_version integer NOT NULL,
    actual_irr numeric NOT NULL,
    committed_irr numeric NOT NULL CHECK (committed_irr >= 0),
    order_commitment_irr numeric NOT NULL CHECK (order_commitment_irr >= 0),
    available_after_irr numeric NOT NULL,
    exception_reason varchar(500),
    PRIMARY KEY (company_id, order_id),
    FOREIGN KEY (company_id, order_id) REFERENCES purchase_order_approvals (company_id, order_id),
    FOREIGN KEY (company_id, budget_id, budget_version)
        REFERENCES purchase_budget_approvals (company_id, budget_id, version),
    CHECK (
        (exception_reason IS NULL AND (available_after_irr >= 0 OR order_commitment_irr = 0))
        OR (exception_reason IS NOT NULL AND length(btrim(exception_reason)) > 0 AND available_after_irr < 0
            AND order_commitment_irr > 0)
    )
);

CREATE INDEX trade_orders_purchase_budget_scope ON trade_orders (company_id, branch_id, order_date)
    WHERE kind = 'purchase';

DO $$
DECLARE
    scoped_table text;
BEGIN
    FOREACH scoped_table IN ARRAY ARRAY[
        'purchase_budgets', 'purchase_budget_versions', 'purchase_budget_approvals',
        'purchase_budget_order_decisions'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', scoped_table);
        EXECUTE format(
            'CREATE POLICY company_scope ON %I USING (company_id = didban_current_company()) '
            'WITH CHECK (company_id = didban_current_company())', scoped_table
        );
    END LOOP;
END;
$$;

CREATE INDEX purchase_return_postings_receipt
    ON purchase_return_postings (company_id, receipt_line_id);

CREATE FUNCTION didban_guard_purchase_budget_decision() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM trade_orders AS purchase
        JOIN purchase_budgets AS budget
          ON budget.company_id = purchase.company_id
         AND budget.branch_id IS NOT DISTINCT FROM purchase.branch_id
        JOIN fiscal_periods AS period
          ON period.company_id = budget.company_id AND period.fiscal_year = budget.fiscal_year
        JOIN purchase_budget_versions AS revision
          ON revision.company_id = budget.company_id AND revision.budget_id = budget.id
        WHERE purchase.company_id = NEW.company_id AND purchase.id = NEW.order_id
          AND purchase.kind = 'purchase' AND budget.id = NEW.budget_id
          AND purchase.order_date BETWEEN period.start_date AND period.end_date
          AND revision.version = NEW.budget_version
          AND (NEW.exception_reason IS NULL OR revision.overrun_policy = 'allow_exception')
          AND NEW.available_after_irr =
              revision.limit_irr - NEW.actual_irr - NEW.committed_irr - NEW.order_commitment_irr
    ) THEN
        RAISE EXCEPTION 'purchase budget decision does not match scope, balances or policy'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER purchase_budget_order_decisions_guard
    BEFORE INSERT ON purchase_budget_order_decisions
    FOR EACH ROW EXECUTE FUNCTION didban_guard_purchase_budget_decision();
