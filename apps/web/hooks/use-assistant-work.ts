'use client';

import { useRef, useState } from 'react';
import { usePathname, useSearchParams } from 'next/navigation';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { navigationCommands } from '@/components/workspace/global-search';
import { useCompany } from '@/components/workspace/company-access-provider';
import { cleanCommand, parseCopyRequest, workCommand, workLabels, type WorkKind } from '@/lib/assistant-commands';
import { normalizeNavigationSearch } from '@/lib/settings-catalog';
import { settlementDirections } from '@/lib/treasury-navigation';

import { type LiveForm, type Reply, type Work } from './use-live-form';

export function useAssistantWork() {
  const { company: { company_id: id }, can, access } = useCompany();
  const router = useRouter();
  const path = usePathname();
  const query = useSearchParams();
  const location = path + '?' + query.toString();
  const [lastLocation, setLocation] = useState(location);
  const [drafts, setDrafts] = useState<Work[]>([]);
  const [active, setActive] = useState<WorkKind | null>(null);
  const [turns, setTurns] = useState<{ request: string; reply: Reply }[]>([]);
  const [panel, setPanel] = useState<'chat' | 'work'>('chat');
  const [focusWork, setFocusWork] = useState(false);
  const form = useRef<LiveForm | null>(null);

  const directions = settlementDirections(can);
  const allowed = {
    sale: can('sales', 'create'), purchase: can('purchasing', 'create'),
    receipt: directions.includes('receipt') && can('settlements', 'create'),
    payment: directions.includes('payment') && can('settlements', 'create'),
  };
  if (lastLocation !== location) {
    setLocation(location);
    setActive(null);
    setPanel('work');
  }
  const base = '/companies/' + id;
  const pages = navigationCommands(id, can, access);
  const extra = [
    ['sales/invoices', 'فاکتورهای فروش', can('sales', 'view')],
    ['purchases/invoices', 'فاکتورهای خرید', can('purchasing', 'view')],
    ['journals/new', 'سند حسابداری جدید', can('journals', 'create')],
    ['inventory/cardex', 'کاردکس کالا', can('inventory', 'view')],
    ['inventory/balances', 'موجودی انبار', can('inventory', 'view')],
    ['finance-work', 'کارهای مالی', can('reports', 'view')],
  ] as const;
  const commands = [
    ...Object.entries(workLabels).filter(([kind]) => allowed[kind as WorkKind])
      .map(([, label]) => ({ label, description: 'فرم جدید', keywords: [label], href: '' })),
    ...extra.filter(([, , visible]) => visible).map(([route, label]) => ({
      href: base + '/' + route, label, description: '', keywords: [label],
    })),
    ...pages,
  ];

  function showWork() {
    setPanel('work');
  }
  function openPage(href: string) {
    setActive(null);
    showWork();
    router.push(href);
  }
  function finish(kind: WorkKind) {
    setDrafts(current => current.filter(item => item.kind !== kind));
    setActive(null);
  }
  function reset() {
    setDrafts([]);
    setActive(null);
    setTurns([]);
    setPanel('chat');
    setFocusWork(false);
  }
  function reply(request: string, result: Reply) {
    setTurns(current => [...current, { request, reply: result }]);
    return true;
  }
  function openDraft(kind: WorkKind, text: string, initial?: Work) {
    if (!allowed[kind]) return reply(text, { text: 'مجوز لازم برای این فرم را ندارید.' });
    const existing = drafts.find(item => item.kind === kind);
    if (existing && initial && existing.order !== initial.order) return reply(text, {
      text: 'فرم تسویهٔ دیگری باز است. ابتدا آن را ذخیره کنید یا از آن انصراف دهید.',
      options: [workLabels[kind]],
    });
    if (!existing) setDrafts(current => [...current, initial ?? { kind }]);
    setActive(kind);
    showWork();
    return reply(text, { text: workLabels[kind] + ' باز شد.' });
  }
  function handle(text: string) {
    const command = cleanCommand(text);
    if (form.current?.busy) return reply(text, { text: 'تا پایان ذخیرهٔ فرم صبر کنید.' });
    const back = /^برگرد به (فرم|فاکتور|دریافت|پرداخت)$/.exec(command);
    if (back) {
      const options = drafts.filter(item => back[1] === 'فرم' || workLabels[item.kind].includes(back[1]));
      if (options.length === 1) return openDraft(options[0].kind, text);
      return reply(text, { text: options.length ? 'کدام فرم؟' : 'فرم بازی پیدا نشد.', options: options.map(item => workLabels[item.kind]) });
    }
    const result = form.current?.run(command);
    if (result?.open) return openDraft(result.open.kind, text, result.open);
    const copy = parseCopyRequest(command);
    if (copy && active !== 'sale') {
      if (drafts.some(item => item.kind === 'sale')) return reply(text, { text: 'فرم فروش باز است. ابتدا آن را انتخاب کنید.', options: ['فاکتور فروش'] });
      return openDraft('sale', text, { kind: 'sale', copy });
    }
    const kind = workCommand(command);
    if (kind) return openDraft(kind, text);
    if (result) {
      if (result.href) openPage(result.href);
      else showWork();
      return reply(text, result);
    }
    const term = normalizeNavigationSearch(command.replace(/^(?:برو به|نمایش|باز کن) /, '').replace(/ (?:رو |را )?(?:باز کن|نشون بده|نشان بده|بیار)$/, ''));
    const matches = commands.filter(entry => entry.href && normalizeNavigationSearch(entry.label) === term);
    if (matches.length === 1) {
      openPage(matches[0].href);
      return reply(text, { text: matches[0].label, href: matches[0].href });
    }
    if (command.startsWith('/') || matches.length > 1) {
      const search = term.replace(/^\//, '');
      const options = commands.filter(entry => entry.keywords.some(key => normalizeNavigationSearch(key).includes(search)));
      return reply(text, { text: options.length ? 'کدام بخش را باز کنم؟' : 'فرمانی پیدا نشد.', options: options.slice(0, 8).map(entry => entry.label) });
    }
    if (/^(?:ثبتش کن|ثبت کن|تأیید کن|تایید کن|ثبت قطعی|ذخیره کن)$/.test(command)) {
      return reply(text, { text: 'جزئیات و نسخهٔ سند را در صفحهٔ جاری بررسی و همان‌جا تأیید کنید.' });
    }
    return false;
  }
  return {
    form, commands, turns, panel, setPanel, focusWork, setFocusWork, drafts, active, setActive,
    allowed, finish, reset, handle, reply, openPage,
  };
}
