import type { Metadata } from 'next';

import { DocumentTemplatesView } from '@/components/company/document-templates-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'سربرگ و قالب اسناد' };

export default function DocumentTemplatesPage() {
  return (
    <RequirePermission module="company_settings" action="view">
      <DocumentTemplatesView />
    </RequirePermission>
  );
}
