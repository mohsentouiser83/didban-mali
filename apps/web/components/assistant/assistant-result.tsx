'use client';

import { useResource } from '@/hooks/use-resource';
import { Button, ButtonLink } from '@/components/ui/button';
import { ErrorState } from '@/components/ui/states';
import { ChatActivity } from './chat-activity';
import { apiRequest } from '@/lib/api/client';
import type { AssistantResult, Explanation, PendingWork } from '@/lib/api/assistant';
import type { StandardReport } from '@/lib/api/standard-reports';
import { ReportTable } from '@/components/reports/standard-report-panel';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { EvidenceLink } from '@/components/financial-review/evidence-link';
import { reviewLabel } from '@/lib/financial-review-format';
import { workAmount } from '@/lib/finance-work-format';

export function recordLink(companyId: string, path: string): string | null {
  const prefix = `/api/companies/${companyId}/`;
  if (!path.startsWith(prefix)) return null;
  const rest = path.slice(prefix.length);
  const trade = /^trade\/(purchase|sale)\/orders\/([\w-]+)\/documents\/(invoice|movement)\/([\w-]+)$/.exec(rest);
  if (trade) return `/companies/${companyId}/${trade[1] === 'purchase' ? 'purchases' : 'sales'}/${trade[2]}/documents/${trade[3]}/${trade[4]}`;
  const settlement = /^settlements\/(receipt|payment)\/([\w-]+)$/.exec(rest);
  if (settlement) return `/companies/${companyId}/treasury/${settlement[1] === 'receipt' ? 'receipts' : 'payments'}?settlement=${settlement[2]}`;
  if (/^journals\/[\w-]+$/.test(rest)) return `/companies/${companyId}/${rest}`;
  return null;
}

export function AssistantResultView({ companyId, result, operation }: { companyId: string; result: AssistantResult; operation: string }) {
  const details = ['open_report', 'explain_finances', 'pending_work'].includes(operation);
  const resource = useResource(details ? result.path : null, (signal) => apiRequest<StandardReport | Explanation | PendingWork[]>(result.path, { signal }));
  const link = recordLink(companyId, result.path);
  if (resource.loading && !resource.data) return <ChatActivity label="در حال دریافت نتیجه…" />;
  return <div className="space-y-2 text-sm leading-7 motion-safe:animate-content-reveal">
    <p className="text-base font-semibold">{result.title}</p>
    {result.version !== null && <p className="text-xs text-muted">نسخهٔ {result.version.toLocaleString('fa-IR')}</p>}
    {link && <ButtonLink variant="soft" href={link}>باز کردن رکورد و بررسی</ButtonLink>}
    {resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button variant="secondary" onClick={resource.reload}>تلاش مجدد</Button>} /> : null}
    {resource.data && !Array.isArray(resource.data) && 'sections' in resource.data && <>
      {resource.data.coverage.map((row) => <p key={row.code} className="text-warning">{row.description}</p>)}
      <ReportTable report={resource.data} />
      <p className="text-xs text-muted">بازهٔ {formatDate(resource.data.basis.start_date)} تا {formatDate(resource.data.basis.end_date)}</p>
    </>}
    {resource.data && !Array.isArray(resource.data) && 'facts' in resource.data && <>
      <p className="text-base leading-8">{resource.data.text}</p>
      {resource.data.coverage_limits.map((limit) => <p key={limit} className="text-warning">{reviewLabel(limit)}</p>)}
      <dl className="space-y-1">{resource.data.facts.map((fact, index) => <div key={`${fact.key}:${index}`} className="flex flex-wrap justify-between gap-2 border-b border-border py-2"><dt>{fact.label}</dt><dd className="space-y-1">{fact.amount_irr === null ? fact.reason ? reviewLabel(fact.reason) : 'نامشخص' : workAmount(fact.amount_irr)}<div><EvidenceLink companyId={companyId} path={fact.source_path} sourceId={fact.source_id}/></div></dd></div>)}</dl>
    </>}
    {Array.isArray(resource.data) && (resource.data.length ? <ul className="divide-y divide-border">
      {resource.data.map(item => <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-3 last:pb-0">
        <div className="min-w-0 flex-1 basis-44">
          <p>{item.reason || 'در انتظار بررسی'}</p>
          <p className="text-xs text-muted">{formatDate(item.due_on)} · {item.amount_irr === null ? 'مبلغ نامشخص' : workAmount(item.amount_irr)}</p>
        </div>
        <ButtonLink variant="soft" className="ms-auto px-3" href={`/companies/${companyId}/finance-work?case=${item.id}`}>بررسی کار</ButtonLink>
      </li>)}
    </ul> : <p className="text-muted">کاری در انتظار اقدام شما نیست.</p>)}
  </div>;
}
