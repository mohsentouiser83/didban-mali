"use client";

import { useCallback, useEffect, useState } from "react";

export function useFormDraft<T>(storageKey: string | null, initialValue: T | (() => T)) {
  const [value, setValue] = useState<T>(() => {
    const fallback = typeof initialValue === "function" ? (initialValue as () => T)() : initialValue;
    if (!storageKey || typeof window === "undefined") return fallback;
    try {
      const raw = window.sessionStorage.getItem(storageKey);
      if (raw) return { ...fallback, ...JSON.parse(raw) };
    } catch {
      // Ignore storage parse/access errors
    }
    return fallback;
  });

  useEffect(() => {
    if (!storageKey || typeof window === "undefined") return;
    try {
      window.sessionStorage.setItem(storageKey, JSON.stringify(value));
    } catch {
      // Ignore quota/access errors
    }
  }, [storageKey, value]);

  const clearDraft = useCallback(() => {
    if (!storageKey || typeof window === "undefined") return;
    try {
      window.sessionStorage.removeItem(storageKey);
    } catch {
      // Ignore storage access errors
    }
  }, [storageKey]);

  return [value, setValue, clearDraft] as const;
}
