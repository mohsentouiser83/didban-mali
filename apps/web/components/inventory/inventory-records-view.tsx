'use client';

import { ArchiveBoxIcon } from '@phosphor-icons/react/dist/csr/BoxArrowDown';
import { PageHeader } from '@/components/ui/page-header';
import { StocktakesPanel } from './stocktakes-panel';

export function InventoryRecordsView(){
  return <>
    <PageHeader icon={<ArchiveBoxIcon size={24}/>} title="انبارگردانی"/>
    <StocktakesPanel/>
  </>;
}
