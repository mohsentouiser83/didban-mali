'use client';

import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { masterApi, type MasterRecord } from '@/lib/api/master-data';

export function acceptsCheckbook(account: MasterRecord) {
  return account.kind === 'bank_account' && account.is_active
    && account.currency_code === 'IRR' && account.bank_account_type === 'current';
}

export function useCreditBanks() {
  const { company: { company_id: id }, can } = useCompany();
  return useResource(can('bank_accounts', 'view') ? `treasury-banks:${id}` : null,
    (signal) => masterApi.list(id, 'bank_account', signal));
}

export function useTreasuryBranches() {
  const { company: { company_id: id }, can } = useCompany();
  return useResource(can('branches','view') ? `treasury-branches:${id}` : null, (signal) => accessApi.listBranches(id, { signal }));
}

export function useTreasuryBranchName(branchId: string | null) {
  const branches = useTreasuryBranches();
  return branchId ? branches.data?.find(row => row.id === branchId)?.name ?? '—' : 'شعبه مرکزی';
}

export function useCreditReferences(branch: string) {
  const { company: { company_id: id }, can, access } = useCompany();
  const branches = useTreasuryBranches();
  const parties = useResource(can('counterparties','view') ? `treasury-parties:${id}` : null, (signal) => masterApi.list(id,'counterparty',signal));
  const banks = useCreditBanks();
  const branchRequired = access?.branch_scope === 'selected';
  return {
    branches, parties, banks, branchRequired,
    branchOptions: [...(branchRequired ? [] : [{ value: '', label: 'شعبه مرکزی' }]), ...(branches.data ?? [])
      .filter((row) => row.is_active && (!branchRequired || access.branch_ids.includes(row.id))).map((row) => ({ value: row.id, label: row.name }))],
    partyOptions: (parties.data ?? []).filter((row) => row.is_active && (!row.branch_id || row.branch_id === branch)).map((row) => ({ value: row.id, label: row.name })),
    bankOptions: (banks.data ?? []).filter((row) => row.is_active && row.currency_code === 'IRR' && (!row.branch_id || row.branch_id === branch)).map((row) => ({ value: row.id, label: row.name })),
  };
}

export const wholeRial = (value: string) => /^\d{1,24}$/.test(value);
export const positiveRial = (value: string) => wholeRial(value) && /[1-9]/.test(value);
