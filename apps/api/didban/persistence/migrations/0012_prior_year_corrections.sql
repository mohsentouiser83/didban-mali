-- D28: a correction dated in a later fiscal year than its original records how
-- income and expense lines are treated. The values are part of the approved
-- revision digest, so the approver sees the exact effect that is posted.
ALTER TABLE journal_versions
    ADD COLUMN prior_year_treatment varchar(30)
        CHECK (prior_year_treatment IN ('prior_period_adjustments', 'current_profit_loss')),
    ADD COLUMN treatment_reason varchar(500)
        CHECK (length(btrim(treatment_reason)) > 0),
    ADD CONSTRAINT journal_versions_treatment_reason CHECK (
        (prior_year_treatment = 'current_profit_loss') = (treatment_reason IS NOT NULL)
    ),
    ADD CONSTRAINT journal_versions_treatment_scope CHECK (
        prior_year_treatment IS NULL OR correction_reason IS NOT NULL
    );
