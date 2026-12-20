import { FinancialReviewView } from '@/components/financial-review/financial-review-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default async function Page({params}: {params: Promise<{analysis:string}>}) {
  const {analysis} = await params;
  return <RequirePermission module="reports" action="view"><FinancialReviewView key={analysis} initialView={analysis}/></RequirePermission>;
}
