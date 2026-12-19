import { FinancialReviewView } from '@/components/financial-review/financial-review-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="reports" action="view"><FinancialReviewView/></RequirePermission>;}
