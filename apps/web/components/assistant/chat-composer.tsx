import { MicrophoneIcon } from '@solar-icons/react/line-duotone/microphone';
import { PaperclipIcon } from '@solar-icons/react/linear/paperclip';
import { Plane2Icon } from '@solar-icons/react/line-duotone/plane-2';
import { useLayoutEffect, useRef, type Ref } from 'react';
import { durationInMilliseconds } from '@/components/ui/reveal';
import { Button } from '@/components/ui/button';
import { TextAreaField } from '@/components/ui/field';
import { useCompany } from '@/components/workspace/company-access-provider';

export function ChatComposer({ input, message, setMessage, placeholder, disabled, busy, centered, onSend, onAttach }: {
  input: Ref<HTMLTextAreaElement>;
  message: string;
  setMessage: (value: string) => void;
  placeholder: string;
  disabled: boolean;
  busy: boolean;
  centered: boolean;
  onSend: () => void;
  onAttach: (kind: 'voice' | 'file') => void;
}) {
  const { can } = useCompany();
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
  const voice = can('reports', 'view');
  const canSend = !!message.trim();
  const showVoice = voice && !canSend && !busy;

  return <form ref={composer} className="flex shrink-0 items-end gap-1 rounded-[1.875rem] border border-border bg-surface p-1.5 shadow-overlay motion-safe:transition-[border-color,box-shadow] motion-control has-[textarea:focus-visible]:border-input-border has-[textarea:focus-visible]:ring-1 has-[textarea:focus-visible]:ring-input-border sm:gap-2 sm:p-2"
    onSubmit={event => { event.preventDefault(); onSend(); }}>
    <Button variant="ghost" className="shrink-0 rounded-full px-0 text-muted hover:text-primary"
      aria-label="پیوست فایل" title="پیوست فایل" aria-haspopup="dialog"
      icon={<PaperclipIcon size={23} aria-hidden />} disabled={disabled}
      onClick={() => onAttach('file')} />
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
    <Button type={showVoice ? 'button' : 'submit'} className="shrink-0 rounded-full px-0"
      aria-label={showVoice ? 'پیام صوتی' : 'ارسال پیام'} title={showVoice ? 'پیام صوتی' : 'ارسال پیام'}
      disabled={disabled || (!showVoice && !canSend)} aria-busy={busy || undefined}
      onClick={showVoice ? () => onAttach('voice') : undefined}
      icon={<span key={showVoice ? 'voice' : 'send'} className="grid place-items-center motion-safe:animate-metric-reveal">
        {showVoice ? <MicrophoneIcon size={23} aria-hidden /> : <Plane2Icon size={22} aria-hidden />}
      </span>} />
  </form>;
}
