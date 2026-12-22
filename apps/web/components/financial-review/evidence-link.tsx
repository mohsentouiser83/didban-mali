'use client';

import { useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, THead, TH, TR, TD } from '@/components/ui/table';
import { TableDataLink } from '@/components/ui/table-data-link';
import { ReportTable } from '@/components/reports/standard-report-panel';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { CreditSnapshot } from '@/lib/api/trade-approval';
import { useResource } from '@/hooks/use-resource';
import { apiRequest } from '@/lib/api/client';
import type { JournalEvidence } from '@/lib/api/financial-review';
import type { StandardReport } from '@/lib/api/standard-reports';
import { amount, evidenceKind, evidenceLocation } from '@/lib/financial-review-format';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';

export type EvidenceTarget = { path: string | null; sourceId?: string | null; label?: string };

export function useEvidenceActions(companyId: string, links: EvidenceTarget[]) {
  const [active, setActive] = useState<{ path: string; kind: 'report' | 'account' | 'credit' }>();
  const actions: RowAction[] = links.flatMap((link, index): RowAction[] => {
    if (!link.path) return [];
    const path = link.path;
    const kind = evidenceKind(companyId, path);
    const href = evidenceLocation(companyId, path, link.sourceId);
    const action = { id: `evidence-${index}`, label: link.label ?? 'بررسی شواهد' };
    if (href && !kind) return [{ ...action, href }];
    if (!kind) return [];
    return [{ ...action, onSelect: () => setActive({ path, kind }) }];
  });
  const dialog = <DialogPresence>{active && <ReportEvidenceDialog companyId={companyId} path={active.path}
    kind={active.kind} onClose={() => setActive(undefined)} />}</DialogPresence>;
  return { actions, dialog };
}

export function EvidenceLink({ companyId, path, sourceId, label }: EvidenceTarget & { companyId: string }) {
  const { actions, dialog } = useEvidenceActions(companyId, [{ path, sourceId, label }]);
  const action = actions[0];
  if (!action) return null;
  return <>{action.href ? <ButtonLink variant="secondary" href={action.href}>{action.label}</ButtonLink>
    : <Button variant="secondary" onClick={action.onSelect}>{action.label}</Button>}{dialog}</>;
}

export function EvidenceRowActions({ companyId, links, label, actions = [] }: {
  companyId: string; links: EvidenceTarget[]; label: string; actions?: RowAction[];
}) {
  const evidence = useEvidenceActions(companyId, links);
  return <><RowActions label={label} actions={[...evidence.actions, ...actions]} />{evidence.dialog}</>;
}

function ReportEvidenceDialog({ companyId, path, kind, onClose }: { companyId: string; path: string; kind: 'report' | 'account' | 'credit'; onClose: () => void }) {
  const {can}=useCompany();
  const [page, setPage] = useState(0);
  const resource = useResource(`financial-source:${path}:${page}`, (signal) => {
    const [base, query = ''] = path.split('?',2);
    const params = new URLSearchParams(query);
    if (kind === 'account') { params.set('offset', String(page * 50)); params.set('limit','50'); }
    return apiRequest<StandardReport | JournalEvidence[] | CreditSnapshot>(`${base}?${params}`, { signal });
  });
  const result = resource.data;
  return <Dialog open title="شواهد مالی" size="lg" onClose={onClose}>
    <div className="space-y-3">
      {resource.loading ? <SkeletonRows/> : resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/> :
        Array.isArray(result) ? <>
          {<Table stickyFirstColumn caption="ردیف‌های مستند حساب" emptyContent={<EmptyState title="ردیف مستندی در این بازه وجود ندارد." />}><THead><tr><TH>سند</TH><TH>تاریخ</TH><TH>حساب</TH><TH>سمت</TH><TH>مبلغ</TH></tr></THead><tbody>{result.length ? result.map(row=><TR key={`${row.journal_id}:${row.journal_version}:${row.position}`}>
            <TD>{can('journals','view')?<TableDataLink href={`/companies/${companyId}/journals/${row.journal_id}?version=${row.journal_version}`}>{row.journal_number ?? 'مشاهدهٔ سند'} · نسخهٔ {row.journal_version.toLocaleString('fa-IR')}</TableDataLink>:row.journal_number??'—'}</TD><TD>{formatDate(row.document_date)}</TD><TD>{row.account_code} · {row.account_title}</TD><TD>{row.side==='debit'?'بدهکار':'بستانکار'}</TD><TD>{amount(row.amount_irr)}</TD>
          </TR>) : null}</tbody></Table>}
          {(page>0||result.length===50) && <div className="flex items-center gap-2"><Button variant="secondary" disabled={!page} onClick={()=>setPage(page-1)}>قبلی</Button><span className="text-sm">صفحهٔ {(page+1).toLocaleString('fa-IR')}</span><Button variant="secondary" disabled={result.length<50} onClick={()=>setPage(page+1)}>بعدی</Button></div>}
        </> : result && 'available_credit_irr' in result ? <><h3 className="font-medium">وضعیت اعتبار مشتری</h3><p className="text-sm text-muted">{result.coverage==='company'?'دامنهٔ شرکت':'شعب مجاز'}</p><dl className="grid gap-3 sm:grid-cols-2 text-sm">{[['سقف اعتبار',result.limit_irr],['ماندهٔ مطالبات',result.open_receivables_irr],['تحویل بدون صورت‌حساب',result.unbilled_deliveries_irr],['تعهد سفارش',result.order_commitments_irr],['اعتبار قابل استفاده',result.available_credit_irr]].map(([label,value])=><div key={label} className="rounded-control bg-canvas p-3"><dt className="text-muted">{label}</dt><dd className="font-medium">{amount(value)}</dd></div>)}</dl></> : result && <><h3 className="font-medium">{result.title}</h3><p className="text-xs text-muted">{formatDate(result.basis.start_date)} تا {formatDate(result.basis.end_date)}</p>{result.coverage.map(row=><p key={row.code} className="text-sm text-warning">{row.description}</p>)}<ReportTable report={result} journalPath={can('journals','view')?`/companies/${companyId}/journals`:undefined}/><p className="text-xs text-muted wrap-anywhere"><bdi>{result.source_version}</bdi></p></>}
    </div>
  </Dialog>;
}
