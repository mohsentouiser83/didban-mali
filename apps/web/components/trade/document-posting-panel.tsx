'use client';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { useState, type ReactNode } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { FormMessage } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { OrderKind } from '@/lib/api/trade-orders';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import type { Resource } from '@/hooks/use-resource';
import { useTradePostingApproval } from '@/hooks/use-trade-posting-approval';
import { errorMessage } from '@/lib/api/messages';
import type { TradeDocument, TradePostingJournal } from '@/lib/api/trade-documents';
import { formatDate, formatDateTime, toPersianDigits } from '@/lib/format';
import { formatOrderAmount } from '@/lib/trade-orders';

export type PostingExportActions = Partial<Record<'lines' | 'entries' | 'matches' | 'layers', ReactNode>>;

export type PostingPreparationProps<T> = {
  initial: T | null;
  onPrepared: (next: T) => void;
  onCancel?: () => void;
};

export function DocumentPostingPanel<T extends TradePostingJournal>({ companyId, orderId, kind, document, resource, label, amount,
  canPrepare, canPost, submitApproval, renderPreparation, renderReview, onPosted }: {
  companyId: string;
  orderId: string;
  kind: OrderKind;
  document: TradeDocument;
  resource: Resource<T | null>;
  label: string;
  amount: (posting: T) => string;
  canPrepare: boolean;
  canPost: boolean;
  submitApproval: (approval: Pick<TradePostingJournal, 'version' | 'digest'>) => Promise<T>;
  renderPreparation: (form: PostingPreparationProps<T>) => ReactNode;
  renderReview: (posting: T, exports: PostingExportActions) => ReactNode;
  onPosted: () => void;
}) {
  const { can } = useCompany();
  const posting = resource.data;
  const [editing, setEditing] = useState(false);

  const approval = useTradePostingApproval(submitApproval, onPrepared, `${label} و سند حسابداری ثبت قطعی شدند.`);

  function onPrepared(next: T) {
    resource.setData(next);
    setEditing(false);
    if (next.status === 'posted') onPosted();
    const target = next.status === 'posted' ? 'trade-posted-journal' : 'trade-open-review';
    window.setTimeout(() => window.document.getElementById(target)?.focus(), 0);
  }

  function closeReview() {
    approval.close();
    if (approval.stale) resource.reload();
  }

  function cancelEdit() {
    setEditing(false);
    window.setTimeout(() => window.document.getElementById('trade-revise')?.focus(), 0);
  }

  const exportPath = `/api/companies/${companyId}/exports/trade/${kind}/orders/${orderId}/documents/${document.document_type}/${document.id}/posting`;
  const canExport = can('reports','export') && can('journals','export');
  function exportActions(record: T): PostingExportActions {
    if (!canExport) return {};
    const query = new URLSearchParams({ version: String(record.version), digest: record.digest });
    const link = (section: keyof PostingExportActions, label: string) => <TableDownloadLinks path={`${exportPath}/${section}`} query={query} label={label}/>;
    return {
      lines: link('lines', 'اقلام'),
      entries: link('entries', 'ردیف‌ها'),
      matches: document.document_type === 'invoice' || kind === 'sale' ? link('matches', 'تطبیق‌ها') : null,
      layers: kind === 'sale' && document.document_type === 'movement' ? link('layers', 'لایه‌های بها') : null,
    };
  }

  const review = approval.review;
  const reviewText = review ? (
    <>
      <p className="text-muted">{formatDate(document.document_date)} · {document.warehouse_name}</p>
      {renderReview(review, exportActions(review))}
    </>
  ) : null;

  return (
    <Panel aria-labelledby="trade-posting-title" className="flex min-w-0 flex-col gap-4">
      <PanelTitle id="trade-posting-title">سند حسابداری {label}</PanelTitle>
      {posting === undefined ? resource.loading ? <SkeletonRows rows={3} /> : (
        <ErrorState message={errorMessage(resource.error)} action={
          <Button variant="secondary" onClick={resource.reload}>تلاش دوباره</Button>
        } />
      ) : posting?.status === 'posted' ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="success">ثبت قطعی</Badge>
              {posting.posted_at ? <time className="text-sm text-muted" dateTime={posting.posted_at}>{formatDateTime(posting.posted_at)}</time> : null}
            </div>
            <ButtonLink variant="soft" icon={detailIcon('evidence')} id="trade-posted-journal" href={`/companies/${companyId}/journals/${posting.journal_id}?version=${posting.version}`}>
              مشاهدهٔ سند حسابداری {posting.journal_number ? <bdi dir="ltr">{posting.journal_number}</bdi> : null}
            </ButtonLink>
          </div>
          {renderReview(posting, exportActions(posting))}
        </>
      ) : canPrepare && document.status === 'draft' && (editing || !posting) ? (
        renderPreparation({ initial: posting, onPrepared, onCancel: posting ? cancelEdit : undefined })
      ) : posting ? (
        <>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <Badge tone="neutral">پیش‌نویس</Badge>
            <span>نسخهٔ {toPersianDigits(String(posting.version))}</span>
            <bdi className="font-medium tabular-nums">{formatOrderAmount(amount(posting))}</bdi>
          </div>
          <DetailActions>
            <Button icon={detailIcon('review')} id="trade-open-review" disabled={resource.loading} onClick={() => approval.open(posting)}>
              {canPost ? 'بازبینی نسخه و ثبت قطعی' : 'مشاهدهٔ نسخهٔ سند'}
            </Button>
            {canPrepare ? (
              <Button id="trade-revise" disabled={resource.loading} variant="soft" icon={detailIcon('edit')} onClick={() => setEditing(true)}>تهیهٔ نسخهٔ تازه</Button>
            ) : null}
          </DetailActions>
        </>
      ) : <p className="text-sm text-muted">پیش‌نویس سند حسابداری هنوز آماده نشده است.</p>}
      <DialogPresence>{review && canPost ? (
        <ConfirmDialog open title={`تأیید نسخه و ثبت قطعی ${label}`}
          description={<>
            {reviewText}
            {approval.stale ? <FormMessage tone="warning">پنجره را ببندید و نسخهٔ جاری سند را بازبینی کنید.</FormMessage> : null}
          </>}
          confirmLabel={`تأیید و ثبت قطعی ${label}`} busy={approval.busy} busyLabel="در حال ثبت قطعی"
          confirmDisabled={approval.stale} onCancel={closeReview} onConfirm={() => void approval.post()} error={approval.formError} />
      ) : review ? (
        <Dialog open title={`نسخهٔ سند حسابداری ${label}`} size="lg" onClose={closeReview}
          footer={<Button variant="secondary" data-initial-focus onClick={closeReview}>بستن</Button>}>
          {reviewText}
        </Dialog>
      ) : null}</DialogPresence>
    </Panel>
  );
}
