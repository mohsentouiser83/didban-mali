'use client';

import { FileArrowUpIcon } from '@phosphor-icons/react';
import { useState, type ReactNode } from 'react';

import { useCompany } from '@/components/workspace/company-access-provider';
import type { WorkbookImport, WorkbookKind } from '@/lib/api/workbooks';

import { Button } from './button';
import { WorkbookImportDrawer } from './workbook-import-drawer';

const modules: Record<WorkbookKind, string> = {
  'chart': 'chart_of_accounts', 'counterparties': 'counterparties', 'items': 'items',
  'warehouses': 'warehouses', 'bank-accounts': 'bank_accounts', 'cashboxes': 'cashboxes',
  'dimensions': 'dimensions', 'manual-journals': 'journals', 'opening-balances': 'journals',
  'bank-statements': 'reconciliation', 'employees': 'payroll', 'opening-inventory': 'inventory',
  'fiscal-invoice-observations': 'tax', 'purchase-budgets': 'budgets', 'opening-assets': 'fixed_assets', 'purchase-orders': 'purchasing', 'sales-orders': 'sales',
  'opening-checks': 'treasury', 'opening-invoices': 'settlements', 'opening-foreign-invoices': 'settlements',
  'replenishment-policies': 'inventory', 'settlement-drafts': 'settlements', 'employment-agreements': 'payroll', 'payroll-attendance': 'payroll',
};

export function WorkbookImportButton({
  kind, onConfirmed, renderResult, title = 'ورود اطلاعات از اکسل', label = 'ورود اطلاعات از اکسل',
}: {
  kind: WorkbookKind;
  title?: string;
  label?: string;
  onConfirmed: () => void;
  renderResult?: (item: WorkbookImport) => ReactNode;
}) {
  const { company, can } = useCompany();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="secondary" aria-haspopup="dialog" icon={<FileArrowUpIcon size={18} aria-hidden />} onClick={() => setOpen(true)}>
        {label}
      </Button>
      {open ? (
        <WorkbookImportDrawer companyId={company.company_id} kind={kind} title={title}
          onClose={() => setOpen(false)} onConfirmed={onConfirmed}
          canExportPreview={can(modules[kind], 'export')} renderResult={renderResult} />
      ) : null}
    </>
  );
}
