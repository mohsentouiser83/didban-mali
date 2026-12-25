import type { Metadata } from 'next';

import { PdfLetterheadView } from '@/components/company/pdf-letterhead-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'سربرگ و پاورقی PDF' };

export default function PdfLetterheadPage() {
  return (
    <RequirePermission module="company_settings" action="view">
      <PdfLetterheadView />
    </RequirePermission>
  );
}
