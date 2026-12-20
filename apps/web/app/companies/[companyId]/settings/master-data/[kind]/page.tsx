import { notFound, redirect } from 'next/navigation';

import { MasterSettingsRoute } from '@/components/ledger/master-settings-routes';
import { masterDataKind, type MasterKind } from '@/lib/api/master-data';

export default async function Page({ params }: { params: Promise<{ companyId: string; kind: string }> }) {
  const { companyId, kind } = await params;
  if (kind === 'employee') redirect(`/companies/${companyId}/payroll`);
  if (!Object.hasOwn(masterDataKind, kind)) notFound();
  return <MasterSettingsRoute key={kind} kind={kind as MasterKind} />;
}
