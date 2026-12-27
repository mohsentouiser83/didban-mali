import { MicrophoneIcon } from '@solar-icons/react/line-duotone/microphone';
import { StopIcon } from '@solar-icons/react/bold/stop';
import { TrashBinTrashIcon } from '@solar-icons/react/line-duotone/trash-bin-trash';
import { PaperclipIcon } from '@solar-icons/react/linear/paperclip';
import { Plane2Icon } from '@solar-icons/react/line-duotone/plane-2';
import { useLayoutEffect, useRef, type Ref } from 'react';
import { durationInMilliseconds } from '@/components/ui/reveal';
import { Button } from '@/components/ui/button';
import { TextAreaField } from '@/components/ui/field';
import type { useVoiceRecorder } from '@/hooks/use-voice-recorder';
import { VoiceDuration, VoiceMeter } from './voice-meter';

export function ChatComposer({ input, message, setMessage, placeholder, disabled, busy, centered, voice, onSendVoice, onSend, onAttach }: {
  input: Ref<HTMLTextAreaElement>;
  message: string;
  setMessage: (value: string) => void;
  placeholder: string;
  disabled: boolean;
  busy: boolean;
  centered: boolean;
  onSend: () => void;
  voice: ReturnType<typeof useVoiceRecorder>;
  onSendVoice: () => void;
  onAttach: () => void;
}) {
  const composer = useRef<HTMLFormElement>(null);
  const previousTop = useRef<number | null>(null);
  useLayoutEffect(() => {
    const node = composer.current;
    if (!node || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const previous = previousTop.current;
    previousTop.current = null;
    const top = node.getBoundingClientRect().top;
    const styles = getComputedStyle(node);
    // Measure both layouts so the input can move without losing keyboard focus.
    const motion = previous === null ? null : node.animate(
      [{ translate: `0 ${previous - top}px` }, { translate: 'none' }],
      { duration: durationInMilliseconds(styles, '--duration-page'), easing: styles.getPropertyValue('--ease-reveal') },
    );
    return () => {
      previousTop.current = node.getBoundingClientRect().top;
      motion?.cancel();
    };
  }, [centered]);
  const { state } = voice;
  const active = state.phase !== 'idle';
  const canSend = !!message.trim();
  const showVoice = voice.enabled && !canSend && !busy;
  const preparing = state.phase === 'starting' || state.phase === 'stopping';
  const uploading = busy && state.phase === 'ready';
  const label = {
    idle: showVoice ? 'پیام صوتی' : 'ارسال پیام',
    starting: 'در انتظار دسترسی به میکروفون',
    recording: 'پایان ضبط',
    stopping: 'آماده‌سازی پیام صوتی',
    ready: uploading ? 'در حال ارسال پیام صوتی' : 'ارسال پیام صوتی',
  }[state.phase];
  const action = {
    idle: showVoice ? () => void voice.start() : undefined,
    starting: undefined,
    recording: voice.stop,
    stopping: undefined,
    ready: onSendVoice,
  }[state.phase];

  return <>
    {state.phase === 'idle' && state.error && <p role="alert" className="mb-2 text-sm text-danger">{state.error}</p>}
    <form ref={composer} className="flex shrink-0 items-end gap-1 rounded-[1.875rem] border border-border bg-surface p-1.5 shadow-overlay motion-safe:transition-[border-color,box-shadow] motion-control has-[textarea:focus-visible]:border-input-border has-[textarea:focus-visible]:ring-1 has-[textarea:focus-visible]:ring-input-border sm:gap-2 sm:p-2"
      onSubmit={event => { event.preventDefault(); if (!active) onSend(); }}
      onKeyDown={event => { if (active && !busy && event.key === 'Escape') voice.cancel(); }}>
      {active ? <>
        <Button variant="ghost" className="shrink-0 rounded-full px-0 text-danger hover:bg-danger-soft"
          aria-label="لغو پیام صوتی" title="لغو پیام صوتی" disabled={busy}
          icon={<TrashBinTrashIcon size={22} aria-hidden />} onClick={voice.cancel} />
        <div key={state.phase} className="flex h-11 min-w-0 flex-1 items-center gap-2 px-1 motion-safe:animate-content-reveal sm:gap-3">
          {state.phase === 'recording' && <VoiceMeter startedAt={state.startedAt} analyser={state.analyser} />}
          {state.phase === 'ready' && !uploading && <>
            <MicrophoneIcon size={21} className="shrink-0 text-primary" aria-hidden />
            <span role="status" className="flex-1 text-sm text-primary">پیام صوتی</span>
            <VoiceDuration seconds={state.seconds} />
          </>}
          {(preparing || uploading) && <span role="status" className="text-sm text-muted">{label}</span>}
        </div>
      </> : <>
        <Button variant="ghost" className="shrink-0 rounded-full px-0 text-muted hover:text-primary"
          aria-label="پیوست فایل" title="پیوست فایل" aria-haspopup="dialog"
          icon={<PaperclipIcon size={23} aria-hidden />} disabled={disabled}
          onClick={onAttach} />
        <div className="min-w-0 flex-1">
          <TextAreaField ref={input} id="assistant-message" label="پیام شما" visuallyHiddenLabel rows={1}
            className="max-h-36 resize-none overflow-y-auto border-0 bg-transparent px-1 py-2 text-base leading-7 [field-sizing:content] focus-visible:outline-none"
            maxLength={500} placeholder={placeholder} value={message} readOnly={disabled} aria-disabled={disabled}
            onChange={event => setMessage(event.target.value)}
            onKeyDown={event => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                onSend();
              }
            }} />
        </div>
      </>}
      <Button type={active || showVoice ? 'button' : 'submit'} className="shrink-0 rounded-full px-0"
        aria-label={label} title={label}
        disabled={(disabled && state.phase !== 'recording') || (!active && !showVoice && !canSend)}
        busy={uploading} aria-busy={busy || preparing || undefined} aria-disabled={preparing || undefined}
        onClick={action}
        icon={<span key={label} className="grid place-items-center motion-safe:animate-metric-reveal">
          {preparing ? <span className="size-5 rounded-full border-2 border-current border-e-transparent motion-safe:animate-spin" />
            : state.phase === 'recording' ? <StopIcon size={18} aria-hidden />
            : !active && showVoice ? <MicrophoneIcon size={23} aria-hidden /> : <Plane2Icon size={22} aria-hidden />}
        </span>} />
    </form>
  </>;
}
