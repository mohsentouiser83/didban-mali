import { redirect } from 'next/navigation';
export default async function Page({params}: {params: Promise<{companyId: string; comparisonId: string}>}) {
  const {companyId, comparisonId} = await params;
  redirect(`/companies/${companyId}/reconciliation/fiscal-comparisons/${comparisonId}`);
}
