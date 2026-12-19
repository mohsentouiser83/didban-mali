'use client';
import { Button } from '@/components/ui/button';

export function InventoryPagination({page,onPage,count}:{page:number;onPage:(page:number)=>void;count:number}){
  return page>0||count>25?<nav aria-label="صفحه‌های فهرست" className="flex justify-between"><Button variant="secondary" disabled={!page} onClick={()=>onPage(page-1)}>قبلی</Button><Button variant="secondary" disabled={count<=25} onClick={()=>onPage(page+1)}>بعدی</Button></nav>:null;
}
