'use client';

import { DownloadIcon } from '@solar-icons/react/linear/download';
import { HistoryIcon } from '@solar-icons/react/line-duotone/history';
import { AddIcon } from '@solar-icons/react/linear/add';
import { WorkspaceHeaderContext } from '@/components/workspace/app-header';
import { startPageCookieName } from '@/lib/last-company';
import { ChatActivity } from './chat-activity';
import { ChatComposer } from './chat-composer';
import { AssistantMessage, UserMessage } from './chat-message';
import { MicrophoneIcon } from '@solar-icons/react/line-duotone/microphone';
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useSearchParams } from 'next/navigation';
import { useCompany } from '@/components/workspace/company-access-provider';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { TextAreaField } from '@/components/ui/field';
import { SelectField, ViewTabs } from '@/components/ui/selection';
import { ErrorState } from '@/components/ui/states';
import { Badge } from '@/components/ui/badge';
import { useAssistantWork } from '@/hooks/use-assistant-work';
import { useVoiceRecorder } from '@/hooks/use-voice-recorder';
import { cn } from '@/lib/cn';
import { useResource } from '@/hooks/use-resource';
import { assistantApi, type AssistantRequest, type Batch, type VoiceNote } from '@/lib/api/assistant';
import { formatJournalAmount } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { errorMessage } from '@/lib/api/messages';
import { BatchInvoiceSummary } from './batch-invoice-summary';
import { InvoiceSourceReview } from './invoice-source-review';
import { AssistantAttachment } from './assistant-attachment';
import { AssistantAnswer } from './assistant-answer';
import { AssistantResultView, recordLink } from './assistant-result';

const operations: Record<string, string> = { draft_invoice: 'پیش‌نویس صورت‌حساب', open_report: 'گزارش مالی', explain_finances: 'تحلیل مالی', pending_work: 'کار‌های در انتظار اقدام من', review_workbook: 'بازبینی اکسل', draft_settlement: 'پیش‌نویس تسویه' };
const voiceLabels: Record<string, string> = { queued: 'در انتظار تبدیل گفتار', review: 'در انتظار بررسی متن', model_unavailable: 'تبدیل گفتار در دسترس نیست', forwarded: 'متن تأیید شد', cancelled: 'لغو شد' };
const batchLabels: Record<string, string> = { ready: 'آمادهٔ پیش‌نویس', awaiting_information: 'اطلاعات ناقص', awaiting_evidence: 'در انتظار مدرک', duplicate: 'تکراری', rejected: 'رد‌شده', skipped: 'رد شد', draft_created: 'پیش‌نویس ایجاد شد', posted: 'ثبت قطعی شد' };

export function AssistantChat({ navigation, children, header, startOnDashboard, userName }: {
  userName: string;
  startOnDashboard: boolean;
  navigation: ReactNode; children: ReactNode; header: ReactNode;
}) {
  const [dashboardFirst, setDashboardFirst] = useState(startOnDashboard);
  const work = useAssistantWork(dashboardFirst);
  const [historyOpen, setHistoryOpen] = useState(false);
  const params = useSearchParams();
  const { company, userId, can } = useCompany();
  const id = company.company_id;
  const allowed = can('reports', 'view') || can('purchasing', 'create') || can('sales', 'create') || can('settlements', 'create');
  const requestedThread = params.get('assistant_thread');
  const continuation = requestedThread && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(requestedThread) ? requestedThread : null;
  const chat = allowed && work.panel === 'chat';
  const [selectedThread, setThread] = useState<string | null | undefined>(continuation ?? undefined);
  const [handledContinuation, setHandledContinuation] = useState(continuation);
  const [message, setMessage] = useState('');
  const [sending, setSending] = useState<{ text: string; key: string; requestId?: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [question, setQuestion] = useState<AssistantRequest | null>(null);
  const [batchQuestion, setBatchQuestion] = useState<{ batch: Batch; request: AssistantRequest } | null>(null);
  const [voiceReview, setVoiceReview] = useState<VoiceNote | null>(null);
  const [sourceReview, setSourceReview] = useState<string | null>(null);
  const [attachment, setAttachment] = useState(false);
  const [visitedWork, setVisitedWork] = useState(!chat);
  if (!chat && !visitedWork) setVisitedWork(true);
  const [visited, setVisited] = useState(chat);
  if (chat && !visited) setVisited(true);
  const input = useRef<HTMLTextAreaElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const retry = useRef<{ text: string; thread: string; key: string } | null>(null);
  if (continuation !== handledContinuation && !busy) {
    setHandledContinuation(continuation);
    if (continuation) {
      work.setPanel('chat');
      if (continuation !== selectedThread) {
        setSending(null);
        setThread(continuation);
        setMessage('');
        setError('');
        setQuestion(null);
        setBatchQuestion(null);
        setVoiceReview(null);
        setSourceReview(null);
        setAttachment(false);
      }
    }
  }
  const voice = useVoiceRecorder(chat && can('reports', 'view') ? `${userId}:${id}:${handledContinuation}` : null);
  const voiceActive = voice.state.phase !== 'idle';
  const threads = useResource((visited || chat) && allowed ? `assistant-threads:${id}:${userId}` : null, (signal) => assistantApi.threads(id, signal));
  const currentThread = selectedThread === undefined ? threads.data?.[0] ?? null : selectedThread;
  const thread = allowed ? currentThread : null;
  const history = useResource(thread ? `assistant:${id}:${thread}` : null, (signal) => assistantApi.history(id, thread!, signal));
  const voices = useResource(thread && can('reports', 'view') ? `voices:${id}:${thread}` : null, (signal) => assistantApi.voices(id, thread!, signal));
  const batches = useResource(thread && (can('purchasing','view') || can('sales','view')) ? `batches:${id}:${thread}` : null, (signal) => assistantApi.batches(id, thread!, signal));
  const pending = sending && (busy || history.loading) && !history.data?.some(row => row.id === sending.requestId)
    ? sending : null;
  const waiting = history.data?.find((row) => row.status === 'waiting');
  const currentVoice = voiceReview ? voices.data?.find((note) => note.id === voiceReview.id) ?? voiceReview : null;
  const pendingVoice = voices.data?.find((row) => row.status !== 'forwarded' && row.status !== 'cancelled');
  const pendingBatch = batches.data?.find((row) => row.status !== 'completed');
  const blocked = !!waiting || !!pendingVoice || !!pendingBatch;
  const loading = [threads, history, voices, batches].some(resource => resource.loading && !resource.data);
  const loadError = threads.error || history.error || voices.error || batches.error;
  const empty = !loading && !loadError && !history.data?.length && !voices.data?.length &&
    !batches.data?.length && !busy && !pending;

  useEffect(() => {
    if (chat && !voiceActive && !loading && !blocked && !loadError && window.matchMedia('(pointer: fine)').matches &&
        !document.activeElement?.matches('[role="tab"], dialog *')) {
      input.current?.focus({ preventScroll: true });
    }
  }, [chat, voiceActive, loading, blocked, loadError]);
  useLayoutEffect(() => { pinned.current = true; }, [handledContinuation]);
  useLayoutEffect(() => {
    const log = scroll.current;
    if (!chat || !log || !pinned.current) return;
    log.scrollTo({ top: log.scrollHeight, behavior: 'auto' });
  }, [history.data?.length, voices.data?.length, batches.data?.length, chat, busy, pending]);
  useLayoutEffect(() => {
    const log = scroll.current;
    const content = log?.firstElementChild;
    if (!log || !content) return;
    const observer = new ResizeObserver(() => {
      if (pinned.current) log.scrollTo({ top: log.scrollHeight, behavior: 'auto' });
    });
    observer.observe(content);
    observer.observe(log);
    return () => observer.disconnect();
  }, [chat, empty]);
  const { reload: reloadHistory } = history;
  const { reload: reloadVoices } = voices;
  const { reload: reloadBatches } = batches;
  useEffect(() => {
    if (!chat || !thread) return;
    const timer = window.setInterval(() => { reloadHistory(); reloadVoices(); reloadBatches(); }, 12000);
    return () => window.clearInterval(timer);
  }, [chat, thread, reloadHistory, reloadVoices, reloadBatches]);

  function changeStartPage(value: string) {
    const key = startPageCookieName(userId, id);
    const secure = window.location.protocol === 'https:' ? '; Secure' : '';
    document.cookie = `${key}=${value}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
    setDashboardFirst(value === 'dashboard');
  }
  function chooseThread(next: string | null) {
    setHistoryOpen(false);
    if (next === thread) return;
    work.setPanel('chat');
    setSending(null);
    pinned.current = true;
    setThread(next);
    setMessage('');
    setError('');
    retry.current = null;
  }
  async function ensureThread() {
    if (thread) return thread;
    const created = await assistantApi.start(id);
    setThread(created.id);
    threads.reload();
    return created.id;
  }
  function refresh() { history.reload(); voices.reload(); batches.reload(); }
  function editMessage(value: string) {
    setMessage(value);
    setError('');
    if (voice.state.phase === 'idle' && voice.state.error) voice.cancel();
  }
  async function sendVoice() {
    if (disabled || voice.state.phase !== 'ready' || !can('reports', 'view')) return;
    const { file, key } = voice.state;
    pinned.current = true;
    setBusy(true);
    setError('');
    try {
      const current = await ensureThread();
      await assistantApi.uploadVoice(id, current, file, key);
      voice.cancel();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
      refresh();
    }
  }
  async function send(text: string) {
    if (!text.trim() || pending || busy || blocked || loading || loadError) return;
    pinned.current = true;
    const key = retry.current?.text === text && retry.current.thread === thread ? retry.current.key : crypto.randomUUID();
    setSending({ text, key });
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const current = await ensureThread();
      retry.current = { text, thread: current, key };
      const request = await assistantApi.text(id, current, { text, request_key: key });
      setSending({ text, key, requestId: request.id });
      retry.current = null;
      refresh();
      if (request.status === 'waiting') setQuestion(request);
    } catch (err) {
      setSending(null);
      setMessage(text);
      setError(errorMessage(err));
      refresh();
    }
    finally { setBusy(false); }
  }
  async function answer(values: Record<string, unknown>) {
    if (!question || !thread) return;
    const next = await assistantApi.answer(id, thread, question, values);
    refresh();
    setQuestion(next.status === 'waiting' ? next : null);
  }
  async function batchAction(batch: Batch, action: Record<string, unknown>) {
    if (!thread) return;
    setBusy(true); setError('');
    try {
      const updated = await assistantApi.batchAction(id, thread, batch, action);
      refresh();
      if (updated.question) openBatchQuestion(updated);
    } catch (err) { setError(errorMessage(err)); refresh(); }
    finally { setBusy(false); }
  }
  function openBatchQuestion(batch: Batch) {
    const question = batch.question;
    const item = batch.items.find((row) => row.id === question?.item_id);
    if (!question || !item) return;
    const invoice = item.candidate.invoice;
    setBatchQuestion({ batch, request: { id: item.id, version: batch.version, status: 'waiting', operation: 'draft_invoice', required_field: question.field,
      question: question.text, result: null, channel: null, context: { kind: invoice.kind, order_id: invoice.order_id ?? '', warehouse_id: invoice.warehouse_id ?? '' } } });
  }
  async function answerBatch(values: Record<string, unknown>) {
    if (!batchQuestion || !thread) return;
    const batch = batchQuestion.batch;
    const updated = await assistantApi.batchAction(id, thread, batch, { action: 'answer', item_id: batchQuestion.request.id, answer: values });
    refresh(); setBatchQuestion(null);
    if (updated.question) openBatchQuestion(updated);
  }
  const disabled = !!pending || busy || blocked || loading || !!loadError;
  const headerControls = allowed ? {
    chat,
    tabs: <ViewTabs label="میز کار" panelIdPrefix="assistant"
      className="top-px w-auto shrink-0 self-stretch border-0 max-sm:gap-x-0 [&>button]:min-h-12 max-sm:[&>button]:px-2 md:[&>button]:h-full"
      value={work.panel} options={[
        { value: 'chat', label: 'گفت‌وگو' },
        { value: 'work', label: work.home ? 'داشبورد' : 'کار جاری' },
      ]} onChange={work.setPanel} />,
    startPage: <div className="mt-3 border-t border-border pt-3">
      <SelectField id="workspace-start" label="صفحهٔ شروع این شرکت" value={dashboardFirst ? 'dashboard' : 'chat'}
        options={[{ value: 'chat', label: 'گفت‌وگو' }, { value: 'dashboard', label: 'داشبورد' }]}
        onChange={event => changeStartPage(event.target.value)} />
    </div>,
  } : null;
  return <div className={cn(chat && 'flex h-dvh flex-col overflow-hidden')}>
    <WorkspaceHeaderContext.Provider value={headerControls}>{header}</WorkspaceHeaderContext.Provider>
    {chat && <main id="assistant-panel-chat" role="tabpanel" aria-labelledby="assistant-tab-chat"
      className="flex min-h-0 flex-1 flex-col bg-canvas">
      <div className="mx-auto flex w-full max-w-4xl shrink-0 items-center justify-end gap-1 px-4 py-1 sm:px-6">
        {thread && <Button variant="ghost" className="me-auto px-2 sm:px-3" icon={<AddIcon size={20} aria-hidden />}
          aria-label="گفت‌وگوی جدید" title="گفت‌وگوی جدید"
          disabled={disabled || voiceActive || !!message.trim()} onClick={() => chooseThread(null)}>
          <span className="max-[360px]:sr-only">گفت‌وگوی جدید</span>
        </Button>}
        <Button variant="ghost" className="px-2 sm:px-3" icon={<HistoryIcon size={20} aria-hidden />}
          disabled={busy || voiceActive || loading || !!message.trim() || !threads.data?.length} onClick={() => setHistoryOpen(true)}>
          تاریخچه
        </Button>
      </div>
      <div className={cn('mx-auto flex min-h-0 w-full max-w-4xl flex-1 flex-col px-4 sm:px-6',
        empty ? 'justify-center-safe overflow-y-auto pb-[10dvh] max-sm:pb-6' : 'pb-3 sm:pb-5')}>
        {empty ? <h1 className="mb-6 text-center text-2xl font-bold leading-relaxed text-foreground motion-safe:animate-content-reveal sm:text-3xl">
          امروز چه کاری انجام دهیم؟
        </h1> : <div ref={scroll} role="log" aria-live="polite" className="min-h-0 flex-1 overflow-y-auto overscroll-contain scrollbar-thin [scrollbar-color:var(--color-border)_transparent] motion-safe:scroll-smooth"
          onScroll={event => {
            const log = event.currentTarget;
            pinned.current = log.scrollHeight - log.clientHeight - log.scrollTop < 72;
          }}>
        <div className="flex min-h-full flex-col justify-end gap-5 pb-5 pt-2 sm:gap-6 sm:pb-7">
        <h1 className="sr-only">گفت‌وگو</h1>
        {loadError ? <ErrorState message={errorMessage(loadError)} action={<Button variant="secondary" onClick={() => { threads.reload(); refresh(); }}>تلاش مجدد</Button>} /> : null}
        {loading && !history.data && !pending && <AssistantMessage><ChatActivity label="در حال دریافت گفت‌وگو…" /></AssistantMessage>}
        {history.data?.map((row) => <div key={row.id === sending?.requestId ? sending.key : row.id} className="space-y-4">
          {row.operation === 'chat_attachment' && row.result ? <UserMessage name={userName}>
            <ButtonLink href={row.result.path} download prefetch={false} variant="ghost"
              className="max-w-full justify-start gap-3 px-0 text-start"
              icon={<DownloadIcon size={21} aria-hidden className="shrink-0" />}>
              <span className="min-w-0">
                <bdi className="block wrap-anywhere">{row.result.title}</bdi>
                <span className="block text-xs text-muted">{Number(row.context?.size_bytes).toLocaleString('fa-IR')} بایت</span>
              </span>
            </ButtonLink>
          </UserMessage> : <UserMessage name={userName} channel={row.channel}>
            {row.message ?? row.result?.title ?? operations[row.operation] ?? row.operation}
          </UserMessage>}
          {row.operation !== 'chat_attachment' && (row.status === 'waiting' || row.result) && <AssistantMessage>
            {row.status === 'waiting' ? <><Badge tone="warning">در انتظار پاسخ</Badge><p className="text-sm">{row.question}</p><Button variant="soft" disabled={busy} onClick={() => setQuestion(row)}>پاسخ به سؤال</Button></> :
              row.result && <AssistantResultView companyId={id} result={row.result} operation={row.operation} />}
          </AssistantMessage>}
        </div>)}
        {voices.data?.map((note) => <AssistantMessage key={note.id}><div className="flex items-center gap-2"><MicrophoneIcon size={18} aria-hidden /><span>{voiceLabels[note.status]}</span></div>
          <ButtonLink href={`${note.path}/source`} download prefetch={false}>فایل صوتی</ButtonLink>
          {note.reviewed_transcript && <p>{note.reviewed_transcript}</p>}
          {!['forwarded','cancelled'].includes(note.status) && <Button variant="soft" onClick={() => setVoiceReview(note)}>بررسی پیام صوتی</Button>}
        </AssistantMessage>)}
        {batches.data?.map((batch) => <AssistantMessage key={batch.id}>
          <div className="flex items-center justify-between"><strong>بررسی صورت‌حساب‌ها ({batch.items.length.toLocaleString('fa-IR')})</strong><Button variant="ghost" disabled={busy} onClick={() => void batchAction(batch, { action: 'refresh' })}>تازه‌سازی</Button></div>
          {batch.items.map((row, index) => <div key={row.id} className="space-y-2 border-t border-border pt-2">
            <p>{(index + 1).toLocaleString('fa-IR')} · {row.candidate.invoice.kind === 'purchase' ? 'خرید' : 'فروش'} · {batchLabels[row.status] ?? row.status}</p>
            {row.subtotal_irr !== null && <p className="text-sm">جمع صورت‌حساب: {formatJournalAmount(row.subtotal_irr, 'IRR')} ریال</p>}
            {row.candidate.invoice.document_date && <p className="text-xs text-muted">تاریخ: {formatDate(row.candidate.invoice.document_date)}</p>}
            {row.candidate.invoice.order_id && <BatchInvoiceSummary invoice={row.candidate.invoice} />}
            {row.candidate.source_id && <Button variant="secondary" onClick={() => setSourceReview(row.candidate.source_id)}>بازبینی مدرک</Button>}
            {row.draft && recordLink(id, row.draft.path) && <ButtonLink href={recordLink(id, row.draft.path)!}>بررسی پیش‌نویس</ButtonLink>}
            {!batch.question && ['ready','awaiting_information','awaiting_evidence'].includes(row.status) && <div className="flex flex-wrap gap-2">
              {row.status === 'ready' && <Button disabled={busy} onClick={() => void batchAction(batch, { action: 'prepare', item_ids: [row.id] })}>تأیید و ایجاد پیش‌نویس</Button>}
              {row.status === 'awaiting_information' && <Button variant="soft" disabled={busy} onClick={() => void batchAction(batch, { action: 'clarify', item_id: row.id })}>رفع ابهام</Button>}
              <Button variant="secondary" disabled={busy} onClick={() => void batchAction(batch, { action: 'skip', item_ids: [row.id] })}>رد کردن</Button>
            </div>}
          </div>)}
          {batch.question && <Button variant="soft" onClick={() => openBatchQuestion(batch)}>پاسخ به سؤال صورت‌حساب</Button>}
        </AssistantMessage>)}
        {pending && <div key={pending.key} className="space-y-4"><UserMessage name={userName}>{pending.text}</UserMessage></div>}
        {(busy || (pending && !loadError)) && <AssistantMessage><ChatActivity /></AssistantMessage>}
        </div>
        </div>}
      {blocked && <p className="mb-2 text-xs text-warning">ابتدا مورد در انتظار بررسی را تکمیل کنید.</p>}
      {error && <p role="alert" className="mb-2 text-sm text-danger">{error}</p>}
      <ChatComposer input={input} message={message} setMessage={editMessage} disabled={disabled} busy={busy} centered={empty}
        voice={voice} onSendVoice={() => void sendVoice()} onAttach={() => setAttachment(true)} onSend={() => void send(message)}
        placeholder="پیام خود را بنویسید…" />
      </div>
    </main>}
    {(visitedWork || !chat) && <div id="assistant-panel-work" role={allowed ? 'tabpanel' : undefined}
      aria-labelledby={allowed ? 'assistant-tab-work' : undefined}
      className={cn('min-w-0', chat ? 'hidden' : 'grid items-start md:grid-cols-[auto_minmax(0,1fr)]')}>
      {navigation}
      {children}
    </div>}
    <DialogPresence>{historyOpen && <Dialog open title="تاریخچهٔ گفت‌وگو" onClose={() => setHistoryOpen(false)}>
      <div className="grid gap-1">
        {threads.data?.map((value, index) => <Button key={value} variant={value === thread ? 'soft' : 'ghost'}
          className="justify-start" aria-current={value === thread ? 'true' : undefined}
          onClick={() => chooseThread(value)}>
          {index === 0 ? 'جدیدترین گفت‌وگو' : `گفت‌وگوی قبلی ${index.toLocaleString('fa-IR')}`}
        </Button>)}
      </div>
    </Dialog>}</DialogPresence>
    <DialogPresence>{sourceReview && <InvoiceSourceReview sourceId={sourceReview} onClose={() => setSourceReview(null)} onUpdated={refresh} />}</DialogPresence>
    <DialogPresence>{question && <AssistantAnswer key={`${question.id}:${question.version}`} request={question} onClose={() => setQuestion(null)} onAnswer={answer} />}</DialogPresence>
    <DialogPresence>{batchQuestion && <AssistantAnswer key={`${batchQuestion.request.id}:${batchQuestion.request.version}`} request={batchQuestion.request} onClose={() => setBatchQuestion(null)} onAnswer={answerBatch} />}</DialogPresence>
    <DialogPresence>{currentVoice && <VoiceReview key={`${currentVoice.id}:${currentVoice.version}`} note={currentVoice} onClose={() => setVoiceReview(null)} onDone={() => { setVoiceReview(null); refresh(); }} />}</DialogPresence>
    <DialogPresence>{attachment && <AssistantAttachment onClose={() => setAttachment(false)} ensureThread={ensureThread} onUpdated={refresh} />}</DialogPresence>
  </div>;
}

function VoiceReview({ note, onClose, onDone }: { note: VoiceNote; onClose: () => void; onDone: () => void }) {
  const [transcript, setTranscript] = useState(note.transcript ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function resolve(value: string | null) {
    setBusy(true); setError('');
    try { await assistantApi.resolveVoice(note, value); onDone(); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }
  return <Dialog open title="بازبینی پیام صوتی" description={voiceLabels[note.status]} onClose={() => { if (!busy) onClose(); }}
    footer={<><Button variant="secondary" disabled={busy} onClick={() => void resolve(null)}>لغو پیام</Button><Button busy={busy} disabled={note.status === 'queued' || !transcript.trim()} onClick={() => void resolve(transcript)}>تأیید و ارسال متن</Button></>}>
    <div className="space-y-3"><ButtonLink href={`${note.path}/source`} download prefetch={false}>دریافت صوت اصلی</ButtonLink>
      {note.status !== 'queued' && <TextAreaField id="assistant-transcript" label="متن بازبینی‌شده" value={transcript} maxLength={500} onChange={(e) => setTranscript(e.target.value)} />}
      {note.model_version && <p className="text-xs text-muted">نسخهٔ مدل: {note.model_version}</p>}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}</div>
  </Dialog>;
}
