import { useState, type ReactNode } from 'react';
import { DirectInvoiceEditor } from '@/components/trade/direct-invoice-editor';
import { orderIcons } from '@/components/trade/order-icons';
import { CreateSettlement } from '@/components/trade/settlement-entry';
import { SettlementDetails } from '@/components/trade/settlement-workspace';
import { Button } from '@/components/ui/button';
import { ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { SearchInput } from '@/components/ui/field';
import { ViewTabs } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import type { useAssistantWork } from '@/hooks/use-assistant-work';
import { LiveFormContext, type Work as Draft } from '@/hooks/use-live-form';
import type { Settlement } from '@/lib/api/settlements';
import { workLabels } from '@/lib/assistant-commands';
import { cn } from '@/lib/cn';
import { toPersianDigits } from '@/lib/format';
import { normalizeNavigationSearch } from '@/lib/settings-catalog';

type Work = ReturnType<typeof useAssistantWork>;

export function CommandList({ commands, onChoose, close }: {
  commands: Work['commands']; onChoose: (command: string) => void; close: () => void;
}) {
  const [query, setQuery] = useState('');
  const term = normalizeNavigationSearch(query);
  const items = commands.filter(entry => entry.keywords.some(keyword => normalizeNavigationSearch(keyword).includes(term)));
  return <Dialog open title="فرمان‌ها" onClose={close}>
    <SearchInput label="جست‌وجوی فرمان‌ها" placeholder="نام عملیات یا بخش" data-initial-focus
      value={query} onChange={event => setQuery(event.target.value)} />
    <div className="mt-3 flex flex-col gap-1">
      {items.map(item => <Button key={item.href + item.label} variant="ghost" className="justify-between text-start"
        onClick={() => { close(); onChoose(item.label); }}>
        {item.label}<span className="max-w-1/2 text-xs text-muted">{item.description}</span>
      </Button>)}
      {!items.length && <p role="status" className="p-3 text-sm text-muted">فرمانی پیدا نشد.</p>}
    </div>
  </Dialog>;
}

export function AssistantWorkArea({ work, full, children, navigation }: {
  work: Work; full: boolean; children: ReactNode; navigation: ReactNode;
}) {
  const { drafts, active } = work;
  const visible = full && !!active;
  const [saving, setSaving] = useState(false);
  return <div id="assistant-panel-work" role={full ? 'tabpanel' : undefined}
    aria-labelledby={full ? 'assistant-tab-work' : undefined}
    className={cn('min-w-0', full && 'min-h-0 overflow-y-auto overscroll-contain',
      full && work.panel === 'chat' && 'max-lg:hidden')}>
    {full && drafts.length > 0 && <ViewTabs label="فضای کار" className="sticky top-0 z-[4] bg-surface px-4"
      value={active ?? 'page'} disabled={saving}
      options={[...drafts.map(item => ({ value: item.kind, label: workLabels[item.kind] })), { value: 'page', label: 'صفحهٔ جاری' }]}
      onChange={tab => work.setActive(tab === 'page' ? null : tab)} />}
    <div hidden={visible} className={cn('min-w-0', !full && 'grid items-start md:grid-cols-[auto_minmax(0,1fr)]')}>
      {/* Keep the sticky sidebar in the workspace grid for the full page scroll range. */}
      <div className={full ? 'hidden' : 'contents'}>{navigation}</div>
      <LiveFormContext.Provider value={full && !visible ? work.form : null}>{children}</LiveFormContext.Provider>
    </div>
    {drafts.map(draft => <DraftPanel key={draft.kind} draft={draft} work={work} onBusy={setSaving} visible={full && active === draft.kind} />)}
  </div>;
}

function DraftPanel({ draft, work, onBusy, visible }: {
  draft: Draft; work: Work; onBusy: (value: boolean) => void; visible: boolean;
}) {
  const { company: { company_id: id } } = useCompany();
  const [cancel, setCancel] = useState(false);
  const [review, setReview] = useState<Settlement>();
  const { kind } = draft;
  const label = workLabels[kind];
  const finish = () => {
    setCancel(false);
    setReview(undefined);
    work.finish(kind);
  };
  const cancelForm = () => setCancel(true);
  const saved = (href: string, version: number) => {
    finish();
    work.reply('', { text: 'پیش‌نویس ذخیره شد · نسخهٔ ' + toPersianDigits(String(version)), href });
    work.openPage(href);
  };
  return <>
    <main hidden={!visible} className="min-w-0 space-y-4 p-4 motion-safe:animate-content-reveal sm:p-5">
      <LiveFormContext.Provider value={visible ? work.form : null}>
        {review ? <SettlementDetails inline item={review} onUpdated={setReview} onClose={finish} />
          : kind === 'sale' || kind === 'purchase' ? <DirectInvoiceEditor kind={kind} onBusy={onBusy}
            layout={{ title: label, icon: kind === 'sale' ? <orderIcons.sale size={24} /> : <orderIcons.purchase size={24} />, tabs: null }}
            workspace={{ onSaved: saved, onCancel: cancelForm, copy: draft.copy }} />
          : <CreateSettlement direction={kind} initialParty={draft.party} workspace={draft}
            onClose={cancelForm} onCreated={item => {
              setReview(item);
              const href = '/companies/' + id + '/treasury/' + (item.direction === 'receipt' ? 'receipts' : 'payments') + '?settlement=' + item.id;
              work.reply('', { text: 'ثبت اولیه انجام شد · ' + item.reference, href });
            }} />}
      </LiveFormContext.Provider>
    </main>
    <ConfirmDialog open={cancel} title="انصراف از فرم" description="مقادیر ذخیره‌نشده حذف می‌شوند."
      confirmLabel="انصراف از فرم" onCancel={() => setCancel(false)} onConfirm={finish} />
  </>;
}
