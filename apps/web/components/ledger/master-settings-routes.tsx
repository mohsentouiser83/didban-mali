'use client';

import { RequirePermission } from '@/components/workspace/require-permission';
import { useCompany } from '@/components/workspace/company-access-provider';
import { masterDataKind, type MasterKind } from '@/lib/api/master-data';

import { CurrenciesView } from './currencies-view';
import { MasterDataView } from './master-data-view';

export function MasterSettingsRoute({ kind }: { kind: MasterKind }) {
  const { company, can } = useCompany();
  const { module } = masterDataKind[kind];
  return (
    <RequirePermission module={module} action="view">
      <MasterDataView companyId={company.company_id} kind={kind}
        canCreate={can(module, 'create')} canEdit={can(module, 'edit')} canDelete={can(module, 'delete')} />
    </RequirePermission>
  );
}

export function CurrenciesSettingsRoute() {
  const { company, can } = useCompany();
  return (
    <RequirePermission module="company_settings" action="view">
      <CurrenciesView companyId={company.company_id} canEdit={can('company_settings', 'edit')} />
    </RequirePermission>
  );
}
