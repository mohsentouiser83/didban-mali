'use client';

import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { chartApi } from '@/lib/api/chart';
import { companyApi } from '@/lib/api/company';
import { masterApi, masterDataKind, type MasterKind, type MasterRecord } from '@/lib/api/master-data';

import { useCompany } from '../components/workspace/company-access-provider';

const lineKinds: MasterKind[] = ['counterparty', 'bank_account', 'cash_box', 'employee', 'project', 'cost_center', 'sales_channel'];

export function useJournalOptions() {
  const { company, access, can } = useCompany();
  const id = company.company_id;
  const allowedKinds = lineKinds.filter(kind => can(masterDataKind[kind].module, 'view'));
  const permissions = [can('chart_of_accounts', 'view'), can('branches', 'view'), can('company_settings', 'view')];
  const [accountsAllowed, branchesAllowed, settingsAllowed] = permissions;

  return useResource(`journal-options:${id}:${permissions.join(':')}:${allowedKinds.join(':')}`, async (signal) => {
    const [accounts, branches, settings, ...masterLists] = await Promise.allSettled([
      accountsAllowed ? chartApi.accounts(id, { signal }) : Promise.resolve([]),
      branchesAllowed ? accessApi.listBranches(id, { signal }) : Promise.resolve([]),
      settingsAllowed ? companyApi.settings(id, { signal }) : Promise.resolve(undefined),
      ...allowedKinds.map((kind) => masterApi.list(id, kind, signal)),
    ] as const);
    const allowedBranches = access?.branch_scope === 'selected' ? new Set(access.branch_ids) : null;
    const records: Partial<Record<MasterKind, MasterRecord[]>> = {};
    for (const [index, result] of masterLists.entries()) {
      if (result.status === 'fulfilled') records[allowedKinds[index]] = result.value.filter((record) => record.is_active);
    }
    const activeAccounts = accounts.status === 'fulfilled'
      ? accounts.value.filter(account => account.level === 'subsidiary' && account.is_active) : [];
    return {
      accounts: activeAccounts,
      accountById: new Map(activeAccounts.map(account => [account.id, account])),
      recordById: new Map(Object.values(records).flat().map(record => [record.id, record])),
      accountsLoaded: accountsAllowed && accounts.status === 'fulfilled',
      branchesLoaded: branchesAllowed && branches.status === 'fulfilled',
      branches: branches.status === 'fulfilled'
        ? branches.value.filter((branch) => branch.is_active && (!allowedBranches || allowedBranches.has(branch.id)))
        : [],
      displayUnit: settings.status === 'fulfilled' ? settings.value?.display_unit : undefined,
      records,
      incomplete: [accounts, branches, settings, ...masterLists].some((result) => result.status === 'rejected'),
      accountsAllowed,
    };
  });
}

export type JournalOptions = NonNullable<ReturnType<typeof useJournalOptions>['data']>;
