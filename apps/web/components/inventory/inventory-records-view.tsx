'use client';

import { ArchiveBoxIcon } from '@phosphor-icons/react/dist/csr/BoxArrowDown';
import { PageHeader } from '@/components/ui/page-header';
import { StocktakesPanel } from './stocktakes-panel';
import { ValuationsPanel } from './valuations-panel';
import { LinkedPurchaseCostPanel } from './linked-purchase-cost-panel';
import { PurchaseCostsPanel } from './purchase-costs-panel';

const labels = {'counts': 'انبارگردانی', 'valuation': 'کاهش ارزش و برگشت', 'costs': 'هزینه\u200cهای خرید و حمل'};

export function InventoryRecordsView({view = 'counts'}: {view?: keyof typeof labels}){
  return <>
    <PageHeader icon={<ArchiveBoxIcon size={24}/>} title={labels[view]}/>
    {view==='counts'?<StocktakesPanel/>:view==='valuation'?<ValuationsPanel/>:<><PurchaseCostsPanel/><LinkedPurchaseCostPanel/></>}
  </>;
}
