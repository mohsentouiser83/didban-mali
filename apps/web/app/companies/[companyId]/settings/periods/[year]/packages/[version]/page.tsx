import { FiscalClosePackageView } from '@/components/ledger/fiscal-close-package-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export const metadata = { title: 'بسته پایان دوره مالی' };
export default async function Page({ params }: { params: Promise<{ year: string; version: string }> }) {
  const { year, version } = await params;
  return <RequirePermission module="reports" action="view"><FiscalClosePackageView year={Number(year)} version={Number(version)}/></RequirePermission>;
}
