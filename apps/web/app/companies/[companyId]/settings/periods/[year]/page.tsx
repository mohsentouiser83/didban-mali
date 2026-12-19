import { FiscalCloseView } from '@/components/ledger/fiscal-close-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export const metadata = { title: 'بستن و بازگشایی دوره مالی' };
export default async function Page({ params }: { params: Promise<{ year: string }> }) {
  const { year } = await params;
  return <RequirePermission module="periods" action="view"><FiscalCloseView year={Number(year)}/></RequirePermission>;
}
