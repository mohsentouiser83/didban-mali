'use client';

import { FileTextIcon } from '@phosphor-icons/react/dist/csr/FileText';

import { PageHeader } from '@/components/ui/page-header';

import { PdfLetterheadPanel } from './pdf-letterhead-panel';

export function PdfLetterheadView() {
  return (
    <>
      <PageHeader
        icon={<FileTextIcon size={24} />}
        title="سربرگ و پاورقی PDF"
        description="لوگو و پاورقی مشترک همهٔ خروجی‌های PDF شرکت"
      />
      <PdfLetterheadPanel />
    </>
  );
}
