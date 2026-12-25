-- Only historical counterparty receivables and payables remain in this register.
DELETE FROM opening_balance_inputs AS input
USING master_data_records AS record
WHERE record.company_id = input.company_id
  AND record.id = input.record_id
  AND record.kind IN ('bank_account', 'cash_box');

ALTER TABLE opening_balance_inputs DROP COLUMN balance_irr;
