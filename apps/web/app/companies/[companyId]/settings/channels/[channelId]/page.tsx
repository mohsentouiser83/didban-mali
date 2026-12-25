import { PaymentChannelRecordView } from '@/components/treasury/payment-channel-record-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({ params }: { params: Promise<{ channelId: string }> }) {
  const { channelId } = await params;
  return <RequirePermission module="payment_channels" action="view"><PaymentChannelRecordView channelId={channelId} /></RequirePermission>;
}
