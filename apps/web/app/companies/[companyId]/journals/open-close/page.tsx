import type { Metadata } from 'next';
import { ManualYearJournalsView } from '@/components/ledger/manual-year-journals-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'افتتاحیه و اختتامیه' };

export default function Page() {
  return <RequirePermission module="journals" action="view"><ManualYearJournalsView /></RequirePermission>;
}
