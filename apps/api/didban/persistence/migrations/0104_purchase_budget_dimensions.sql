ALTER TABLE trade_orders
    ADD COLUMN project_id uuid,
    ADD COLUMN cost_center_id uuid,
    ADD COLUMN project_kind varchar(20) GENERATED ALWAYS AS ('project'::varchar) STORED,
    ADD COLUMN cost_center_kind varchar(20) GENERATED ALWAYS AS ('cost_center'::varchar) STORED,
    ADD FOREIGN KEY (company_id, project_id, project_kind)
        REFERENCES master_data_records (company_id, id, kind),
    ADD FOREIGN KEY (company_id, cost_center_id, cost_center_kind)
        REFERENCES master_data_records (company_id, id, kind);

ALTER TABLE purchase_budgets
    DROP CONSTRAINT purchase_budgets_company_id_fiscal_year_branch_id_key,
    ADD COLUMN project_id uuid,
    ADD COLUMN cost_center_id uuid,
    ADD COLUMN project_kind varchar(20) GENERATED ALWAYS AS ('project'::varchar) STORED,
    ADD COLUMN cost_center_kind varchar(20) GENERATED ALWAYS AS ('cost_center'::varchar) STORED,
    ADD FOREIGN KEY (company_id, project_id, project_kind)
        REFERENCES master_data_records (company_id, id, kind),
    ADD FOREIGN KEY (company_id, cost_center_id, cost_center_kind)
        REFERENCES master_data_records (company_id, id, kind),
    ADD CONSTRAINT purchase_budget_dimension_scope
        UNIQUE NULLS NOT DISTINCT (company_id, fiscal_year, branch_id, project_id, cost_center_id);

ALTER TABLE purchase_budget_order_decisions
    DROP CONSTRAINT purchase_budget_order_decisions_pkey,
    ADD PRIMARY KEY (company_id, order_id, budget_id);

CREATE OR REPLACE FUNCTION didban_guard_purchase_budget_decision() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM trade_orders AS purchase
        JOIN purchase_budgets AS budget
          ON budget.company_id = purchase.company_id
         AND budget.branch_id IS NOT DISTINCT FROM purchase.branch_id
         AND (budget.project_id IS NULL OR budget.project_id = purchase.project_id)
         AND (budget.cost_center_id IS NULL OR budget.cost_center_id = purchase.cost_center_id)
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
