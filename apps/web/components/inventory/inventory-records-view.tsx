'use client';

import { ArchiveBoxIcon } from '@phosphor-icons/react';
import { useState } from 'react';
import { ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { PromotionalIssuesPanel } from './promotional-issues-panel';
import { BranchTransfersPanel } from './branch-transfers-panel';
import { StocktakesPanel } from './stocktakes-panel';
import { ValuationsPanel } from './valuations-panel';
import { LinkedPurchaseCostPanel } from './linked-purchase-cost-panel';
import { PurchaseCostsPanel } from './purchase-costs-panel';
import { ConsignmentsPanel } from './consignments-panel';

export function InventoryRecordsView(){
  const {company:{company_id:id}}=useCompany();
  const [view,setView]=useState('counts');
  return <>
    <PageHeader icon={<ArchiveBoxIcon size={24}/>} title="عملیات انبار" actions={<ButtonLink href={`/companies/${id}/inventory`}>موجودی انبار</ButtonLink>}/>
    <Panel><SelectField id="inventory-records-view" label="نوع عملیات" value={view} options={[{value:'counts',label:'انبارگردانی'},{value:'valuation',label:'کاهش ارزش و برگشت'},{value:'consignment',label:'کالای امانی'},{value:'costs',label:'هزینه‌های خرید و حمل'},{value:'branch-transfer',label:'انتقال بین شعب'},{value:'promotion',label:'کالای تبلیغاتی'}]} onChange={(e)=>setView(e.target.value)}/></Panel>
    {view==='counts'?<StocktakesPanel/>:view==='valuation'?<ValuationsPanel/>:view==='consignment'?<ConsignmentsPanel/>:view==='branch-transfer'?<BranchTransfersPanel/>:view==='promotion'?<PromotionalIssuesPanel/>:<><PurchaseCostsPanel/><LinkedPurchaseCostPanel/></>}
  </>;
}
