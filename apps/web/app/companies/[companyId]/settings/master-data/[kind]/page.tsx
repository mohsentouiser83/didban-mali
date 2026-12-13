import { notFound } from 'next/navigation';

import { MasterSettingsRoute } from '@/components/ledger/master-settings-routes';
import { masterDataKind, type MasterKind } from '@/lib/api/master-data';

export default async function Page({ params }: { params: Promise<{ kind: string }> }) {
  const { kind } = await params;
  if (!Object.hasOwn(masterDataKind, kind)) notFound();
  return <MasterSettingsRoute key={kind} kind={kind as MasterKind} />;
}
