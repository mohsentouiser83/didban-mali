'use client';

import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useRef, useState } from 'react';

import { isApiError } from '@/lib/api/client';

// Load server data for a view. The previous data stays visible while a reload
// runs, a superseded request is aborted, and an expired session returns the
// user to sign-in. `key` identifies the request; null disables loading.

type Loaded<T> = { key: string | null; requestKey: string; data?: T; error?: unknown };

export type Resource<T> = {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  reload: () => void;
  setData: (data: T) => void;
};

export function useResource<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>): Resource<T> {
  const router = useRouter();
  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  });

  const [nonce, setNonce] = useState(0);
  const [loaded, setLoaded] = useState<Loaded<T>>({ key: null, requestKey: '' });
  const requestKey = key === null ? '' : `${key}#${nonce}`;

  useEffect(() => {
    if (key === null) return;
    const controller = new AbortController();
    loadRef.current(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setLoaded({ key, requestKey, data });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        const status = isApiError(error) ? error.status : 0;
        if (status === 401) {
          setLoaded({ key, requestKey, error });
          router.replace('/login');
          return;
        }
        const keepData = status === 0 || status >= 500;
        setLoaded((current) => ({ key, requestKey, data: keepData && current.key === key ? current.data : undefined, error }));
      },
    );
    return () => controller.abort();
  }, [key, requestKey, router]);

  const reload = useCallback(() => setNonce((value) => value + 1), []);
  const setData = useCallback((data: T) => setLoaded({ key, requestKey, data }), [key, requestKey]);

  return {
    data: key !== null && loaded.key === key ? loaded.data : undefined,
    error: loaded.requestKey === requestKey ? loaded.error : undefined,
    loading: key !== null && loaded.requestKey !== requestKey,
    reload,
    setData,
  };
}
