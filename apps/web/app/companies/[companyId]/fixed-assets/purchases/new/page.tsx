'use client';

import { DirectInvoiceEditor } from '@/components/trade/direct-invoice-editor';
import { orderIcons } from '@/components/trade/order-icons';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  const Icon = orderIcons.purchase;
  return <RequirePermission module="asset_register" action="view">
    <RequirePermission module="purchasing" action="create">
      <DirectInvoiceEditor kind="purchase" assetsOnly onBusy={() => {}}
        layout={{ title: 'ثبت فاکتور خرید دارایی', icon: <Icon size={24} />, tabs: null }} />
    </RequirePermission>
  </RequirePermission>;
}
