'use client';

import { FileArrowUpIcon } from '@phosphor-icons/react';
import { useState, type ReactNode } from 'react';

import { useCompany } from '@/components/workspace/company-access-provider';
import { workbooksApi, type WorkbookImport, type WorkbookKind } from '@/lib/api/workbooks';

import { Button, ButtonLink } from './button';
import { WorkbookImportDrawer } from './workbook-import-drawer';

export function WorkbookImportButton({
  kind, onConfirmed, renderResult, title = 'ورود اطلاعات از اکسل',
}: {
  kind: WorkbookKind;
  title?: string;
  onConfirmed: () => void;
  renderResult?: (item: WorkbookImport) => ReactNode;
}) {
  const { company } = useCompany();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="secondary" aria-haspopup="dialog" icon={<FileArrowUpIcon size={18} aria-hidden />} onClick={() => setOpen(true)}>
        ورود اطلاعات از اکسل
      </Button>
      {open ? (
        <WorkbookImportDrawer companyId={company.company_id} kind={kind} title={title}
          onClose={() => setOpen(false)} onConfirmed={onConfirmed}
          renderResult={renderResult ?? ((item) => (
            <ButtonLink href={workbooksApi.source(company.company_id, kind, item.id)} download prefetch={false}>
              دریافت فایل منبع
            </ButtonLink>
          ))} />
      ) : null}
    </>
  );
}
