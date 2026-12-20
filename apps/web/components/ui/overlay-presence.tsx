'use client';

import { createContext, isValidElement, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

const noop = () => {};
const OverlayPresenceContext = createContext({ exiting: false, ownsExit: false, onExited: noop });

// Keep a conditionally rendered overlay (including its form and record props)
// mounted through its exit. A parent route unmount still removes it immediately.
export function OverlayPresence({ children }: { children: ReactNode }) {
  const parent = useContext(OverlayPresenceContext);
  const child = isValidElement(children) ? children : null;
  const [retained, setRetained] = useState(child);
  if (child && child !== retained) setRetained(child);

  const exiting = !child && retained !== null;
  const onExited = useCallback(() => setRetained(null), []);
  const context = useMemo(() => ({
    exiting: parent.exiting || exiting,
    ownsExit: exiting,
    onExited: exiting ? onExited : parent.onExited,
  }), [parent, exiting, onExited]);

  // A wrapper that stops rendering an overlay internally may have no animation
  // to report. Release its retained props even in that case.
  useEffect(() => {
    if (!exiting) return;
    const timer = window.setTimeout(onExited, 1000);
    return () => window.clearTimeout(timer);
  }, [exiting, onExited]);

  return <OverlayPresenceContext.Provider value={context}>{child ?? retained}</OverlayPresenceContext.Provider>;
}

export function useOverlayPresence() {
  return useContext(OverlayPresenceContext);
}

export function afterOverlayMotion(element: HTMLElement, finish: () => void) {
  const animations = element.getAnimations();
  if (!animations.length || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    finish();
    return;
  }
  let cancelled = false;
  void Promise.allSettled(animations.map(animation => animation.finished)).then(() => {
    if (!cancelled) finish();
  });
  return () => { cancelled = true; };
}
