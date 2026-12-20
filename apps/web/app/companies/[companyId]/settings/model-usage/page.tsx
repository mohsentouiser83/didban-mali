import { notFound } from 'next/navigation';
import { getSessionState } from '@/lib/server-session';
import { ModelUsageView } from '@/components/financial-review/model-usage-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page(){
  const state = await getSessionState();
  if (state.kind !== 'signed_in' || !state.me.user.is_installation_admin) notFound();
  return <RequirePermission module="company_settings" action="view"><ModelUsageView/></RequirePermission>;}
