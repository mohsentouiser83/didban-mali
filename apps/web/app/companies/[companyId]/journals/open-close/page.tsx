import type { Metadata } from 'next';
import { OpeningBalancesView } from '@/components/ledger/opening-balances-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata: Metadata = { title: 'استقرار اول دوره' };

export default function Page() {
  return <RequirePermission module="journals" action="view"><OpeningBalancesView /></RequirePermission>;
}
