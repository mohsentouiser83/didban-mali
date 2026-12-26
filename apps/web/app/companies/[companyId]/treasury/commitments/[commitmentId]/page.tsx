import { CommitmentDetailsView } from '@/components/treasury/commitment-details-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({ params }: { params: Promise<{ commitmentId: string }> }) {
  const { commitmentId } = await params;
  return <RequirePermission module="treasury_commitments" action="view"><CommitmentDetailsView commitmentId={commitmentId} /></RequirePermission>;
}
