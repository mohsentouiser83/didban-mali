import { BankStatusView } from '@/components/reconciliation/reconciliation-reports-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata = { title: 'وضعیت تطبیق حساب‌های بانکی' };

export default function Page() {
  return (
    <RequirePermission module="reconciliation" action="view">
      <RequirePermission module="bank_accounts" action="view">
        <BankStatusView />
      </RequirePermission>
    </RequirePermission>
  );
}
