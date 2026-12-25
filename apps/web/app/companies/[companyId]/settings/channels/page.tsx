import { PaymentChannelsView } from '@/components/treasury/payment-channels-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="payment_channels" action="view"><PaymentChannelsView /></RequirePermission>;
}
