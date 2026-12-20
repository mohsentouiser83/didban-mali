import { CreditManagementView } from '@/components/trade/credit-management';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata = { title: 'مدیریت اعتبار مشتریان' };

export default function Page() {
  return <RequirePermission module="sales" action="view"><CreditManagementView /></RequirePermission>;
}
