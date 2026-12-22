import { SettlementWorkspace } from '@/components/trade/settlement-workspace';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({searchParams}: {searchParams: Promise<{check?: string; settlement?: string}>}) {
  const {check,settlement}=await searchParams;
  return <RequirePermission module="settlements" action="view"><RequirePermission module="purchasing" action="view"><RequirePermission module="counterparties" action="view"><SettlementWorkspace direction="payment" initialCheckId={check} initialSettlementId={settlement} /></RequirePermission></RequirePermission></RequirePermission>;
}
