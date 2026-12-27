import { InvoiceRegisterView } from '@/components/trade/invoice-register-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="asset_register" action="view">
    <RequirePermission module="purchasing" action="view">
      <InvoiceRegisterView kind="purchase" assetsOnly />
    </RequirePermission>
  </RequirePermission>;
}
