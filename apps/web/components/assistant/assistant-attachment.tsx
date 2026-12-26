import { MicrophoneIcon } from '@solar-icons/react/line-duotone/microphone';
import { useRef, useState } from 'react';
import { Button, ButtonLink } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FileField } from '@/components/ui/field';
import { ViewTabs } from '@/components/ui/selection';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useVoiceRecorder } from '@/hooks/use-voice-recorder';
import { assistantApi, type Intake } from '@/lib/api/assistant';
import { errorMessage } from '@/lib/api/messages';
import type { OrderKind } from '@/lib/api/trade-orders';

type AttachmentKind = 'voice' | 'file' | OrderKind;
const maxBytes = 5 * 1024 * 1024;

export function AssistantAttachment({ kind, onClose, ensureThread, onUpdated }: {
  kind: 'voice' | 'file';
  onClose: () => void;
  ensureThread: () => Promise<string>;
  onUpdated: () => void;
}) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const [mode, setMode] = useState<AttachmentKind>(kind);
  const [files, setFiles] = useState<{ file: File; key: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sent, setSent] = useState(0);
  const uploaded = useRef<Intake[]>([]);
  const recorder = useVoiceRecorder(file => selectFiles([file]));
  const invoice = mode === 'sale' || mode === 'purchase';
  const options = [
    { value: 'file' as const, label: 'فایل' },
    ...(can('purchasing', 'create') ? [{ value: 'purchase' as const, label: 'صورت‌حساب خرید' }] : []),
    ...(can('sales', 'create') ? [{ value: 'sale' as const, label: 'صورت‌حساب فروش' }] : []),
  ];
  const locked = busy || sent > 0;
  const invalid = files.find(({ file }) => file.size > maxBytes);
  const fileError = invalid ? `حجم «${invalid.file.name}» بیشتر از ۵ مگابایت است.` : error;

  function selectFiles(list: File[]) {
    setFiles(list.map(file => ({ file, key: crypto.randomUUID() })));
    setError('');
  }

  async function upload() {
    if (busy || !files.length || invalid) return;
    setBusy(true);
    setError('');
    try {
      const thread = await ensureThread();
      if (mode === 'voice') {
        await assistantApi.uploadVoice(id, thread, files[0].file, files[0].key);
      } else if (mode === 'file') {
        for (const { file, key } of files.slice(sent)) {
          await assistantApi.attach(id, thread, file, key);
          setSent(count => count + 1);
        }
      } else {
        for (const { file } of files.slice(uploaded.current.length)) {
          uploaded.current.push(await assistantApi.uploadInvoice(id, mode, file));
          setSent(count => count + 1);
        }
        await assistantApi.createBatch(id, thread, files[0].key, uploaded.current.map(source => ({
          source_id: source.id, invoice: { operation: 'draft_invoice', kind: mode },
        })));
      }
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
      onUpdated();
    }
  }

  return <Dialog open title={mode === 'voice' ? 'ارسال پیام صوتی' : 'پیوست فایل'}
    onClose={() => { if (!busy) onClose(); }}
    footer={<Button busy={busy} disabled={!files.length || !!invalid || recorder.recording || recorder.starting}
      onClick={() => void upload()}>{mode === 'file' ? 'ارسال فایل' : 'ارسال برای بررسی'}</Button>}>
    <div className="space-y-3">
      {kind === 'file' && options.length > 1 && <ViewTabs label="نوع پیوست" value={mode} options={options}
        disabled={locked} onChange={value => { setMode(value); selectFiles([]); }} />}
      {mode === 'voice' && <div className="space-y-2">
        <Button variant={recorder.recording ? 'destructive' : 'secondary'} busy={recorder.starting} disabled={busy}
          icon={<MicrophoneIcon size={18} aria-hidden />} onClick={() => recorder.recording ? recorder.stop() : void recorder.start()}>
          {recorder.recording ? 'پایان ضبط' : 'ضبط از میکروفون'}
        </Button>
        {recorder.recording && <p role="status" className="text-sm text-danger">در حال ضبط صوت</p>}
        {recorder.error && <p role="alert" className="text-sm text-danger">{recorder.error}</p>}
        {files.length > 0 && <p className="text-sm text-muted">{files[0].file.name}</p>}
      </div>}
      {invoice && <ButtonLink href={assistantApi.templateUrl(id, mode)} download prefetch={false}>قالب اکسل صورت‌حساب</ButtonLink>}
      <FileField key={mode} id="assistant-file" label={mode === 'voice' ? 'فایل صوتی' : invoice ? 'فایل‌های صورت‌حساب' : 'فایل‌های پیوست'}
        required multiple={mode !== 'voice'} disabled={locked || recorder.recording || recorder.starting}
        accept={mode === 'voice' ? 'audio/ogg,audio/webm,audio/wav,audio/mp4' : invoice ? '.xlsx,.pdf,.png,.jpg,.jpeg' : undefined}
        hint="حداکثر ۵ مگابایت برای هر فایل" error={fileError}
        onChange={event => selectFiles(Array.from(event.target.files ?? []))} />
      {mode === 'file' && sent > 0 && <p role="status" className="text-sm text-muted">
        {sent.toLocaleString('fa-IR')} از {files.length.toLocaleString('fa-IR')} فایل ارسال شد.
      </p>}
    </div>
  </Dialog>;
}
