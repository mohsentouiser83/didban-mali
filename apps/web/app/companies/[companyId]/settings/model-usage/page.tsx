import { ModelUsageView } from '@/components/financial-review/model-usage-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page(){return <RequirePermission module="company_settings" action="view"><ModelUsageView/></RequirePermission>;}
