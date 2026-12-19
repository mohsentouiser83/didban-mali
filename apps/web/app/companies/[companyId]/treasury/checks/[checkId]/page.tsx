import { CheckDetailsView } from '@/components/treasury/check-details-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({ params }: { params: Promise<{ checkId: string }> }) {
  const { checkId } = await params;
  return <RequirePermission module="treasury" action="view"><CheckDetailsView checkId={checkId} /></RequirePermission>;
}
