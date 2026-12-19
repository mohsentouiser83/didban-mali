import { notFound } from 'next/navigation';
import { BankStatusView, LedgerReconciliationView } from '@/components/reconciliation/reconciliation-reports-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export const metadata = { title: 'کنترل‌های مغایرت‌گیری' };
export default async function Page({ params }: { params: Promise<{ report: string }> }) {
  const { report } = await params;
  if (report === 'bank-status') return <RequirePermission module="reconciliation" action="view"><RequirePermission module="bank_accounts" action="view"><BankStatusView/></RequirePermission></RequirePermission>;
  if (report !== 'inventory' && report !== 'receipt' && report !== 'payment') notFound();
  return <RequirePermission module="reconciliation" action="view"><RequirePermission module="reports" action="view"><RequirePermission module={report === 'inventory' ? 'inventory' : report === 'receipt' ? 'sales' : 'purchasing'} action="view">{report === 'inventory' ? <LedgerReconciliationView kind={report}/> : <RequirePermission module="settlements" action="view"><RequirePermission module="counterparties" action="view"><LedgerReconciliationView kind={report}/></RequirePermission></RequirePermission>}</RequirePermission></RequirePermission></RequirePermission>;
}
