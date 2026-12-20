'use client';

import { ArchiveBoxIcon } from '@phosphor-icons/react/dist/csr/BoxArrowDown';
import { PageHeader } from '@/components/ui/page-header';
import { PromotionalIssuesPanel } from './promotional-issues-panel';
import { BranchTransfersPanel } from './branch-transfers-panel';
import { StocktakesPanel } from './stocktakes-panel';
import { ValuationsPanel } from './valuations-panel';
import { LinkedPurchaseCostPanel } from './linked-purchase-cost-panel';
import { PurchaseCostsPanel } from './purchase-costs-panel';
import { ConsignmentsPanel } from './consignments-panel';

const labels = {'counts': 'انبارگردانی', 'valuation': 'کاهش ارزش و برگشت', 'consignment': 'کالای امانی', 'costs': 'هزینه\u200cهای خرید و حمل', 'branch-transfer': 'انتقال بین شعب', 'promotion': 'کالای تبلیغاتی'};

export function InventoryRecordsView({view = 'counts'}: {view?: keyof typeof labels}){
  return <>
    <PageHeader icon={<ArchiveBoxIcon size={24}/>} title={labels[view]}/>
    {view==='counts'?<StocktakesPanel/>:view==='valuation'?<ValuationsPanel/>:view==='consignment'?<ConsignmentsPanel/>:view==='branch-transfer'?<BranchTransfersPanel/>:view==='promotion'?<PromotionalIssuesPanel/>:<><PurchaseCostsPanel/><LinkedPurchaseCostPanel/></>}
  </>;
}
