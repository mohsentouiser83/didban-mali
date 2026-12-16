CREATE INDEX journal_versions_prepayment_source ON journal_versions (
    company_id, (operation->>'source_journal_id')
) WHERE operation->>'workflow' = 'period_adjustment'
      AND operation->>'kind' = 'prepayment_recognition';
