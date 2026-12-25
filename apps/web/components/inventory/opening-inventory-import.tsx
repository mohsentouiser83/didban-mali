'use client';

import { ButtonLink } from '@/components/ui/button';
import { WorkbookImportButton } from '@/components/ui/workbook-import-button';
import { useCompany } from '@/components/workspace/company-access-provider';

export function OpeningInventoryImport({ onConfirmed, showLabel = false }: {
  onConfirmed: () => void;
  showLabel?: boolean;
}) {
  const { company, can } = useCompany();
  if (!can('inventory', 'import')) return showLabel ? <p>دسترسی ورود موجودی افتتاحیه لازم است.</p> : null;

  return <WorkbookImportButton kind="opening-inventory" title="ورود موجودی افتتاحیه"
    showLabel={showLabel} label="ورود موجودی افتتاحیه" onConfirmed={onConfirmed}
    renderResult={value => can('journals', 'view') && value.effects.map(effect =>
      <ButtonLink key={effect.id} href={`/companies/${company.company_id}/journals/${effect.id}`}>مشاهدهٔ پیش‌نویس</ButtonLink>)}
  />;
}
