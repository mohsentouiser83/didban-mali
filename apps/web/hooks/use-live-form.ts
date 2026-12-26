import { createContext, useContext, useLayoutEffect, type RefObject } from 'react';
import type { WorkKind, parseCopyRequest } from '@/lib/assistant-commands';

export type Work = { kind: WorkKind; party?: string; order?: string; branch?: string; copy?: ReturnType<typeof parseCopyRequest> };
export type Reply = { open?: Work; text: string; href?: string; options?: string[] };
type FormHandler = (command: string) => Reply | undefined;
export type LiveForm = { run: FormHandler; busy: boolean };
export const LiveFormContext = createContext<RefObject<LiveForm | null> | null>(null);

// The visible editor owns the values and validation. Commands always use its
// latest committed render, including changes made directly in the form.
export function useLiveForm(enabled: boolean, busy: boolean, run: FormHandler) {
  const targetRef = useContext(LiveFormContext);
  useLayoutEffect(() => {
    if (!targetRef || !enabled) return;
    const handler = { run, busy };
    targetRef.current = handler;
    return () => { if (targetRef.current === handler) targetRef.current = null; };
  });
}

