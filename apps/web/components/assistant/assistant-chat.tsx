'use client';

import { ChatCircleDotsIcon } from '@phosphor-icons/react/dist/csr/ChatCircleDots';
import { PaperPlaneTiltIcon } from '@phosphor-icons/react/dist/csr/PaperPlaneTilt';
import { XIcon } from '@phosphor-icons/react/dist/csr/X';
import { MicrophoneIcon } from '@phosphor-icons/react/dist/csr/Microphone';
import { PaperclipIcon } from '@phosphor-icons/react/dist/csr/Paperclip';
import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useCompany } from '@/components/workspace/company-access-provider';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { TextAreaField, FileField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { SkeletonRows, ErrorState } from '@/components/ui/states';
import { Badge } from '@/components/ui/badge';
import { useVoiceRecorder } from '@/hooks/use-voice-recorder';
import { useResource } from '@/hooks/use-resource';
import { assistantApi, type AssistantRequest, type Batch, type VoiceNote, type Intake } from '@/lib/api/assistant';
import type { OrderKind } from '@/lib/api/trade-orders';
import { formatJournalAmount } from '@/lib/journal-format';
import { formatDate } from '@/lib/format';
import { errorMessage } from '@/lib/api/messages';
import { BatchInvoiceSummary } from './batch-invoice-summary';
import { InvoiceSourceReview } from './invoice-source-review';
import { AssistantAnswer } from './assistant-answer';
import { AssistantResultView, recordLink } from './assistant-result';

const operations: Record<string, string> = { draft_invoice: 'پیش‌نویس صورتحساب', open_report: 'گزارش مالی', explain_finances: 'تحلیل مالی', pending_work: 'کارهای در انتظار اقدام من', review_workbook: 'بازبینی اکسل', draft_settlement: 'پیش‌نویس تسویه' };
const voiceLabels: Record<string, string> = { queued: 'در انتظار تبدیل گفتار', review: 'در انتظار بررسی متن', model_unavailable: 'تبدیل گفتار در دسترس نیست', forwarded: 'متن تأیید شد', cancelled: 'لغو شد' };
const batchLabels: Record<string, string> = { ready: 'آمادهٔ پیش‌نویس', awaiting_information: 'اطلاعات ناقص', awaiting_evidence: 'در انتظار مدرک', duplicate: 'تکراری', rejected: 'رد شده', skipped: 'رد شد', draft_created: 'پیش‌نویس ایجاد شد', posted: 'ثبت قطعی شد' };

export function AssistantChat() {
  const { company, userId, can } = useCompany();
  const id = company.company_id;
  const allowed = can('reports', 'view') || can('purchasing', 'create') || can('sales', 'create') || can('settlements', 'create');
  const requestedThread = useSearchParams().get('assistant_thread');
  const continuation = requestedThread && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(requestedThread) ? requestedThread : null;
  const [open, setOpen] = useState(Boolean(continuation));
  const [selectedThread, setThread] = useState<string | null>(continuation);
  const [handledContinuation, setHandledContinuation] = useState(continuation);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [question, setQuestion] = useState<AssistantRequest | null>(null);
  const [batchQuestion, setBatchQuestion] = useState<{ batch: Batch; request: AssistantRequest } | null>(null);
  const [voiceReview, setVoiceReview] = useState<VoiceNote | null>(null);
  const [sourceReview, setSourceReview] = useState<string | null>(null);
  const [attachment, setAttachment] = useState<'voice' | 'invoice' | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const retry = useRef<{ text: string; thread: string; key: string } | null>(null);
  if (continuation !== handledContinuation && !busy) {
    setHandledContinuation(continuation);
    if (continuation) {
      setOpen(true);
      if (continuation !== selectedThread) {
        setThread(continuation);
        setMessage('');
        setError('');
        setQuestion(null);
        setBatchQuestion(null);
        setVoiceReview(null);
        setSourceReview(null);
        setAttachment(null);
      }
    }
  }
  const threads = useResource(open && allowed ? `assistant-threads:${id}:${userId}` : null, (signal) => assistantApi.threads(id, signal));
  const thread = allowed ? selectedThread ?? threads.data?.[0] ?? null : null;
  const history = useResource(thread ? `assistant:${id}:${thread}` : null, (signal) => assistantApi.history(id, thread!, signal));
  const voices = useResource(thread && can('reports', 'view') ? `voices:${id}:${thread}` : null, (signal) => assistantApi.voices(id, thread!, signal));
  const batches = useResource(thread && (can('purchasing','view') || can('sales','view')) ? `batches:${id}:${thread}` : null, (signal) => assistantApi.batches(id, thread!, signal));
  const waiting = history.data?.find((row) => row.status === 'waiting');
  const currentVoice = voiceReview ? voices.data?.find((note) => note.id === voiceReview.id) ?? voiceReview : null;
  const pendingVoice = voices.data?.find((row) => row.status !== 'forwarded' && row.status !== 'cancelled');
  const pendingBatch = batches.data?.find((row) => row.status !== 'completed');
  const blocked = !!waiting || !!pendingVoice || !!pendingBatch;
  const loading = threads.loading || history.loading || voices.loading || batches.loading;
  const loadError = threads.error || history.error || voices.error || batches.error;

  useEffect(() => { if (open && allowed) input.current?.focus(); }, [open, allowed]);
  useEffect(() => { scroll.current?.scrollTo({ top: scroll.current.scrollHeight }); }, [history.data, voices.data, batches.data, open]);
  const { reload: reloadHistory } = history;
  const { reload: reloadVoices } = voices;
  const { reload: reloadBatches } = batches;
  useEffect(() => {
    if (!open || !thread) return;
    const timer = window.setInterval(() => { reloadHistory(); reloadVoices(); reloadBatches(); }, 12000);
    return () => window.clearInterval(timer);
  }, [open, thread, reloadHistory, reloadVoices, reloadBatches]);

  function close() { setOpen(false); window.setTimeout(() => trigger.current?.focus(), 0); }
  async function ensureThread() {
    if (thread) return thread;
    const created = await assistantApi.start(id);
    setThread(created.id);
    threads.reload();
    return created.id;
  }
  function refresh() { history.reload(); voices.reload(); batches.reload(); }
  async function send(text: string) {
    if (!text.trim() || busy || blocked || loading || loadError) return;
    setBusy(true); setError('');
    try {
      const current = await ensureThread();
      if (retry.current?.text !== text || retry.current.thread !== current) retry.current = { text, thread: current, key: crypto.randomUUID() };
      const request = await assistantApi.text(id, current, { text, request_key: retry.current.key });
      setMessage(''); retry.current = null; refresh();
      if (request.status === 'waiting') setQuestion(request);
    } catch (err) { setError(errorMessage(err)); refresh(); }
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
  if (!allowed) return null;
  return <>
    <Button ref={trigger} aria-label="باز کردن دستیار هوشمند" aria-expanded={open} onClick={() => open ? close() : setOpen(true)}
      className="fixed bottom-4 left-4 z-40 size-14 rounded-full px-0 shadow-overlay sm:bottom-6 sm:left-6"
      icon={<ChatCircleDotsIcon size={28} weight="duotone" aria-hidden />}><span className="sr-only">دستیار هوشمند</span></Button>
    <section data-open={open} inert={!open} role="dialog" aria-modal="false" aria-labelledby="assistant-title" onKeyDown={(e) => { if (e.key === 'Escape' && !question && !voiceReview && !attachment && !batchQuestion && !sourceReview) { e.stopPropagation(); close(); } }}
      className="fixed bottom-4 left-4 z-40 hidden h-[min(640px,calc(100dvh-2rem))] w-[min(440px,calc(100vw-2rem))] flex-col overflow-hidden rounded-summary border border-border bg-surface shadow-overlay motion-panel origin-bottom-left data-[open=true]:flex sm:bottom-6 sm:left-6">
      <header className="flex items-center justify-between gap-2 border-b border-border p-3">
        <div className="flex items-center gap-2"><ChatCircleDotsIcon size={27} weight="duotone" className="text-primary" aria-hidden /><div><h2 id="assistant-title" className="font-semibold">دستیار هوشمند</h2><p className="max-w-56 truncate text-xs text-muted">{company.name}</p></div></div>
        <Button variant="ghost" aria-label="بستن دستیار" icon={<XIcon size={18} aria-hidden />} onClick={close}><span className="sr-only">بستن</span></Button>
      </header>
      {(threads.data?.length ?? 0) > 1 && <div className="border-b border-border px-3 py-2"><SelectField id="assistant-thread" label="گفتگو" value={thread ?? ''} disabled={busy} onChange={(e) => { setThread(e.target.value); setError(''); }}
        options={(threads.data ?? []).map((value, index) => ({ value, label: index === 0 ? 'جدیدترین گفتگو' : `گفتگوی قبلی ${index.toLocaleString('fa-IR')}` }))} /></div>}
      <div ref={scroll} role="log" aria-live="polite" className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
        {loadError ? <ErrorState message={errorMessage(loadError)} action={<Button variant="secondary" onClick={() => { threads.reload(); refresh(); }}>تلاش مجدد</Button>} /> : null}
        {loading && !history.data && <SkeletonRows rows={3} />}
        {!loading && !loadError && !history.data?.length && !voices.data?.length && !batches.data?.length && <div className="space-y-3 py-3">
          <p className="text-sm">چطور می‌توانم کمک کنم؟</p>
          <div className="flex flex-wrap gap-2">{[
            ...(can('reports','view') ? ['کارهای منتظر من', 'گزارش سود و زیان', 'وضعیت نقدینگی'] : []),
            ...(can('purchasing','create') ? ['پیش نویس فاکتور خرید'] : []),
            ...(can('sales','create') ? ['پیش نویس فاکتور فروش'] : []),
            ...(can('settlements','create') && can('sales','view') ? ['پیش نویس دریافت'] : []),
            ...(can('settlements','create') && can('purchasing','view') ? ['پیش نویس پرداخت'] : []),
          ].map((text) => <Button key={text} variant="soft" disabled={busy} onClick={() => void send(text)}>{text}</Button>)}</div>
        </div>}
        {history.data?.map((row) => <div key={row.id} className="space-y-2">
          <div className="ms-7 rounded-control bg-primary-soft px-3 py-2 text-sm">{row.message ?? row.result?.title ?? operations[row.operation] ?? row.operation}{row.channel && row.channel !== 'application' && <span className="block text-xs text-muted">{row.channel === 'telegram' ? 'تلگرام' : 'بله'}</span>}</div>
          <div className="me-4 space-y-2 rounded-control border border-border bg-canvas p-3">
            {row.status === 'waiting' ? <><Badge tone="warning">در انتظار پاسخ</Badge><p className="text-sm">{row.question}</p><Button variant="soft" disabled={busy} onClick={() => setQuestion(row)}>پاسخ به سؤال</Button></> :
              row.result && <AssistantResultView companyId={id} result={row.result} operation={row.operation} />}
          </div>
        </div>)}
        {voices.data?.map((note) => <div key={note.id} className="space-y-2 rounded-control border border-border p-3 text-sm"><div className="flex items-center gap-2"><MicrophoneIcon size={18} aria-hidden /><span>{voiceLabels[note.status]}</span></div>
          <ButtonLink href={`${note.path}/source`} download prefetch={false}>فایل صوتی</ButtonLink>
          {note.reviewed_transcript && <p>{note.reviewed_transcript}</p>}
          {!['forwarded','cancelled'].includes(note.status) && <Button variant="soft" onClick={() => setVoiceReview(note)}>بررسی پیام صوتی</Button>}
        </div>)}
        {batches.data?.map((batch) => <div key={batch.id} className="space-y-2 rounded-control border border-border p-3 text-sm">
          <div className="flex items-center justify-between"><strong>بررسی صورتحساب‌ها ({batch.items.length.toLocaleString('fa-IR')})</strong><Button variant="ghost" disabled={busy} onClick={() => void batchAction(batch, { action: 'refresh' })}>تازه‌سازی</Button></div>
          {batch.items.map((row, index) => <div key={row.id} className="space-y-2 border-t border-border pt-2">
            <p>{(index + 1).toLocaleString('fa-IR')} · {row.candidate.invoice.kind === 'purchase' ? 'خرید' : 'فروش'} · {batchLabels[row.status] ?? row.status}</p>
            {row.subtotal_irr !== null && <p className="text-sm">جمع صورتحساب: {formatJournalAmount(row.subtotal_irr, 'IRR')} ریال</p>}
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
          {batch.question && <Button variant="soft" onClick={() => openBatchQuestion(batch)}>پاسخ به سؤال صورتحساب</Button>}
        </div>)}
        {busy && <SkeletonRows rows={1} label="در حال پردازش" />}
      </div>
      <form className="space-y-2 border-t border-border p-3" onSubmit={(event) => { event.preventDefault(); void send(message); }}>
        {blocked && <p className="text-xs text-warning">ابتدا مورد در انتظار بررسی را تکمیل کنید.</p>}
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        <TextAreaField ref={input} id="assistant-message" label="پیام شما" rows={2} maxLength={500} placeholder="درخواست خود را بنویسید…" value={message} disabled={blocked || busy || !!loadError} onChange={(e) => setMessage(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(message); } }} />
        <div className="flex gap-2">
          {can('reports','view') && <Button variant="secondary" aria-label="پیام صوتی" icon={<MicrophoneIcon size={18} aria-hidden />} disabled={blocked || busy || loading || !!loadError} onClick={() => setAttachment('voice')}>صوت</Button>}
          {(can('purchasing','create') || can('sales','create')) && <Button variant="secondary" icon={<PaperclipIcon size={18} aria-hidden />} disabled={blocked || busy || loading || !!loadError} onClick={() => setAttachment('invoice')}>صورتحساب</Button>}
          <Button type="submit" className="ms-auto" icon={<PaperPlaneTiltIcon size={18} aria-hidden />} disabled={blocked || !message.trim() || loading || !!loadError} busy={busy}>ارسال</Button>
        </div>
      </form>
    </section>
    <DialogPresence>{sourceReview && <InvoiceSourceReview sourceId={sourceReview} onClose={() => setSourceReview(null)} onUpdated={refresh} />}</DialogPresence>
    <DialogPresence>{question && <AssistantAnswer key={`${question.id}:${question.version}`} request={question} onClose={() => setQuestion(null)} onAnswer={answer} />}</DialogPresence>
    <DialogPresence>{batchQuestion && <AssistantAnswer key={`${batchQuestion.request.id}:${batchQuestion.request.version}`} request={batchQuestion.request} onClose={() => setBatchQuestion(null)} onAnswer={answerBatch} />}</DialogPresence>
    <DialogPresence>{currentVoice && <VoiceReview key={`${currentVoice.id}:${currentVoice.version}`} note={currentVoice} onClose={() => setVoiceReview(null)} onDone={() => { setVoiceReview(null); refresh(); }} />}</DialogPresence>
    <DialogPresence>{attachment && <AssistantAttachment kind={attachment} onClose={() => setAttachment(null)} ensureThread={ensureThread} onDone={() => { setAttachment(null); refresh(); }} />}</DialogPresence>
  </>;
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

function AssistantAttachment({ kind, onClose, ensureThread, onDone }: { kind: 'voice' | 'invoice'; onClose: () => void; ensureThread: () => Promise<string>; onDone: () => void }) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const [tradeKind, setTradeKind] = useState<OrderKind>(can('purchasing','create') ? 'purchase' : 'sale');
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const key = useRef(crypto.randomUUID());
  const uploaded = useRef<Intake[]>([]);
  const [hasUploaded, setHasUploaded] = useState(false);
  const recorder = useVoiceRecorder((file) => { setFiles([file]); key.current = crypto.randomUUID(); });
  async function upload() {
    setBusy(true); setError('');
    try {
      const thread = await ensureThread();
      if (kind === 'voice') await assistantApi.uploadVoice(id, thread, files[0], key.current);
      else {
        for (const file of files.slice(uploaded.current.length)) {
          uploaded.current.push(await assistantApi.uploadInvoice(id, tradeKind, file));
          setHasUploaded(true);
        }
        await assistantApi.createBatch(id, thread, key.current, uploaded.current.map((source) => ({ source_id: source.id, invoice: { operation: 'draft_invoice', kind: tradeKind } })));
      }
      onDone();
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }
  return <Dialog open title={kind === 'voice' ? 'ارسال پیام صوتی' : 'دریافت صورتحساب'} onClose={() => { if (!busy) onClose(); }} footer={<Button busy={busy} disabled={!files.length || recorder.recording || recorder.starting} onClick={() => void upload()}>ارسال برای بررسی</Button>}>
    <div className="space-y-3">
      {kind === 'invoice' && <SelectField id="assistant-intake-kind" label="نوع صورتحساب" value={tradeKind} disabled={busy || hasUploaded} onChange={(e) => setTradeKind(e.target.value as OrderKind)}
        options={[...(can('purchasing','create') ? [{ value: 'purchase', label: 'خرید' }] : []), ...(can('sales','create') ? [{ value: 'sale', label: 'فروش' }] : [])]} />}
      {kind === 'voice' && <div className="space-y-2">
        <Button variant={recorder.recording ? 'destructive' : 'secondary'} busy={recorder.starting} disabled={busy} icon={<MicrophoneIcon size={18} aria-hidden />}
          onClick={() => recorder.recording ? recorder.stop() : void recorder.start()}>{recorder.recording ? 'پایان ضبط' : 'ضبط از میکروفون'}</Button>
        {recorder.recording && <p role="status" className="text-sm text-danger">در حال ضبط صوت</p>}
        {recorder.error && <p role="alert" className="text-sm text-danger">{recorder.error}</p>}
        {files.length > 0 && <p className="text-sm text-muted">{files[0].name}</p>}
      </div>}
      {kind === 'invoice' && <ButtonLink href={assistantApi.templateUrl(id, tradeKind)} download prefetch={false}>قالب اکسل صورتحساب</ButtonLink>}
      <FileField id="assistant-file" label={kind === 'voice' ? 'فایل صوتی' : 'فایل‌های صورتحساب'} required multiple={kind === 'invoice'} disabled={busy || hasUploaded || recorder.recording || recorder.starting}
        accept={kind === 'voice' ? 'audio/ogg,audio/webm,audio/wav,audio/mp4' : '.xlsx,.pdf,.png,.jpg,.jpeg'}
        hint="حداکثر ۵ مگابایت برای هر فایل" onChange={(e) => { setFiles(Array.from(e.target.files ?? [])); key.current = crypto.randomUUID(); }} />
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
    </div>
  </Dialog>;
}
