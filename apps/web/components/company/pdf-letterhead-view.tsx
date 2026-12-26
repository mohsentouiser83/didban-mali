'use client';

import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';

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
