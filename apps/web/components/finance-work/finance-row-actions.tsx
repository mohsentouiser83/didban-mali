'use client';

import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useEvidenceActions, type EvidenceTarget } from '@/components/financial-review/evidence-link';
import type { WorkSource } from '@/lib/api/finance-work';
import { useFinanceWorkActions } from './work-case-form';

export function FinanceRowActions({ label, work, workLabel, evidence = [], actions = [] }: {
  label: string;
  work?: WorkSource;
  workLabel?: string;
  evidence?: EvidenceTarget[];
  actions?: RowAction[];
}) {
  const { company } = useCompany();
  const workCase = useFinanceWorkActions(work, workLabel);
  const documents = useEvidenceActions(company.company_id, evidence);
  return <>
    <RowActions label={label} actions={[...documents.actions, ...workCase.actions, ...actions]} />
    {documents.dialog}{workCase.dialog}
  </>;
}
