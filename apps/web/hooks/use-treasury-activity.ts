import { useCompany } from '@/components/workspace/company-access-provider';
import { useReportRange } from '@/components/workspace/workspace-report-date';
import { accessApi } from '@/lib/api/access';
import { masterApi, masterDataKind } from '@/lib/api/master-data';
import { treasuryDocumentsApi, type ActivityInstrument } from '@/lib/api/treasury-documents';
import { useResource } from './use-resource';

const labels = {
  cash_box: masterDataKind.cash_box.label,
  bank_account: masterDataKind.bank_account.label,
  employee: 'تنخواه',
};

function useAccountActivity(kind: ActivityInstrument, query: URLSearchParams) {
  const { company: { company_id: id }, can } = useCompany();
  const allowed = can('cash_activity', 'view') && can(masterDataKind[kind].module, 'view');
  const report = useResource(allowed ? `treasury-activity:${id}:${kind}:${query}` : null, async signal => {
    const [accounts, activity] = await Promise.all([
      masterApi.list(id, kind, signal),
      treasuryDocumentsApi.allActivity(id, kind, query, signal),
    ]);
    const names = new Map(accounts.map(account => [account.id, account.name]));
    return activity.map(row => ({
      ...row,
      name: names.get(row.instrument_id) ?? row.instrument_id,
      typeLabel: labels[kind],
    }));
  });
  return { allowed, label: labels[kind], ...report };
}

export function useTreasuryActivity() {
  const { company: { company_id: id }, can } = useCompany();
  const { range } = useReportRange();
  const query = new URLSearchParams(range);
  const reports = [
    useAccountActivity('cash_box', query),
    useAccountActivity('bank_account', query),
    useAccountActivity('employee', query),
  ].filter(report => report.allowed);
  const branches = useResource(reports.length && can('branches', 'view') ? `treasury-branches:${id}` : null,
    signal => accessApi.listBranches(id, { signal }));
  const branchNames = new Map(branches.data?.map(branch => [branch.id, branch.name]));
  return {
    allowed: reports.length > 0,
    loading: reports.some(report => report.loading),
    accounts: reports.flatMap(report => report.error ? [] : report.data ?? []),
    failures: reports.filter(report => report.error),
    branches,
    branchNames,
  };
}
