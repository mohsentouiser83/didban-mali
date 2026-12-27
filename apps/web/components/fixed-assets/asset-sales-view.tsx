'use client';

import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DialogPresence } from '@/components/ui/dialog';
import { useNavigationRouter } from '@/components/ui/navigation-motion';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { DocumentStatusBadge, documentStatusLabels } from '@/components/trade/document-status-badge';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { fixedAssetsApi } from '@/lib/api/fixed-assets';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';
import { RetirementDialog } from './asset-activity-forms';

export function AssetSalesView() {
  const { company: { company_id: id }, can } = useCompany();
  const router = useNavigationRouter();
  const [creating, setCreating] = useState(false);
  const sales = useResource(`asset-sales:${id}`, signal => fixedAssetsApi.sales(id, signal));
  const canCreate = can('asset_retirement', 'create') && can('treasury', 'create');
  const detail = (assetId: string) => `/companies/${id}/fixed-assets/${assetId}?tab=retirement`;
  return <>
    <PageHeader title="فروش دارایی" icon={<BuildingsIcon size={24} />}
      actions={canCreate && <Button onClick={() => setCreating(true)}>ثبت فروش دارایی</Button>} />
    <Panel>
      {sales.loading ? <SkeletonRows /> : sales.error ? <ErrorState message={errorMessage(sales.error)}
        action={<Button onClick={sales.reload}>تلاش مجدد</Button>} /> :
        <Table stickyFirstColumn caption="فروش دارایی" emptyContent={<EmptyState title="فروش دارایی ثبت نشده است." />}>
          <THead><tr><TH>دارایی</TH><TH>کد</TH><TH>تاریخ فروش</TH><TH>وجه دریافتی</TH><TH>وضعیت</TH></tr></THead>
          <tbody>{sales.data?.map(row => {
            const href = detail(row.asset_id);
            return <TR key={row.asset_id} detail={href}>
              <TD><TableDataLink href={href}>{row.name}</TableDataLink></TD>
              <TD><bdi>{row.code}</bdi></TD>
              <TD>{row.retired_on && formatDate(row.retired_on)}</TD>
              <TD>{row.proceeds_irr && formatOrderAmount(row.proceeds_irr)}</TD>
              <TD value={row.status ? documentStatusLabels[row.status] : undefined}>{row.status && <DocumentStatusBadge status={row.status} />}</TD>
            </TR>;
          })}</tbody>
        </Table>}
    </Panel>
    <DialogPresence>{creating && <RetirementDialog mode="sale" onClose={() => setCreating(false)}
      onSaved={assetId => { setCreating(false); sales.reload(); router.push(detail(assetId)); }} />}</DialogPresence>
  </>;
}
