import { useLayoutEffect, useRef } from 'react';

export function durationInMilliseconds(styles: CSSStyleDeclaration, token: string): number {
  const value = styles.getPropertyValue(token).trim();
  return Number.parseFloat(value) * (value.endsWith('ms') ? 1 : 1000);
}

const reveals = {
  page: 'motion-safe:animate-page-reveal',
  content: 'motion-safe:animate-content-reveal',
  metric: 'motion-safe:animate-metric-reveal',
  results: 'motion-safe:animate-results-reveal',
};

export function revealSurface(node: HTMLElement, kind: keyof typeof reveals) {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  node.classList.remove(...Object.values(reveals));
  void getComputedStyle(node).animationName;
  node.classList.add(reveals[kind]);
}

/** Reuse the mounted surface so selection, scroll and form state survive updates. */
export function useReveal<T extends HTMLElement>(value: string, kind: keyof typeof reveals = 'content') {
  const ref = useRef<T>(null);
  const previous = useRef(value);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node || previous.current === value) return;
    previous.current = value;
    revealSurface(node, kind);
  }, [value, kind]);
  return ref;
}
