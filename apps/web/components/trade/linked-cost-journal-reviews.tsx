'use client';

import { PanelTitle } from '@/components/ui/panel';
import { ButtonLink } from '@/components/ui/button';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import type { LinkedCostJournal } from '@/lib/api/trade-documents';
import { toPersianDigits } from '@/lib/format';
import { PostingJournalEntries } from './posting-journal-entries';

export function LinkedCostJournalReviews({rows}:{rows:LinkedCostJournal[]}) {
  const {company:{company_id:id},can}=useCompany();
  const branches=useResource(can('branches','view')?`linked-automatic-cost-branches:${id}`:null,signal=>accessApi.listBranches(id,{signal}));
  return <section className="space-y-4 rounded-control border border-border p-3">
    <PanelTitle>اسناد مرتبط اصلاح بهای خرید</PanelTitle>
    {rows.map(row=><div key={row.journal_id} className="space-y-2">
      <p className="font-medium">{branches.data?.find(branch=>branch.id===row.branch_id)?.name??(row.branch_id?`شعبه ${row.branch_id.slice(0,8)}`:'بدون شعبه')} · نسخهٔ {toPersianDigits(String(row.version))}</p>
      <PostingJournalEntries entries={row.entries} caption="آرتیکل‌های سند مرتبط اصلاح بها"/>
      <ButtonLink href={`/companies/${id}/journals/${row.journal_id}`}>مشاهدهٔ سند مرتبط</ButtonLink>
    </div>)}
  </section>;
}
