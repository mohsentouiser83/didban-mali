'use client';

import { useState } from 'react';

import { useToast } from '@/components/ui/toast';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { isApiError } from '@/lib/api/client';
import type { TradePostingJournal } from '@/lib/api/trade-documents';

export function tradePostingVersionConflict(error: unknown) {
  return isApiError(error) && error.status === 409 && (error.field === 'version' || error.field === 'digest');
}

export function useTradePostingApproval<T extends TradePostingJournal>(
  postVersion: (approval: Pick<TradePostingJournal, 'version' | 'digest'>) => Promise<T>,
  onPosted: (posting: T) => void,
  successMessage: string,
) {
  const toast = useToast();
  const [review, setReview] = useState<T>();
  const [stale, setStale] = useState(false);
  const { busy, formError, submit, clearErrors } = useFormSubmit('trade-posting-approval');

  function open(snapshot: T) {
    clearErrors();
    setStale(false);
    setReview(snapshot);
  }

  function close() {
    if (!busy) setReview(undefined);
  }

  async function post() {
    if (!review || stale || busy) return;
    const saved = await submit(async () => {
      try {
        return await postVersion({ version: review.version, digest: review.digest });
      } catch (error) {
        if (tradePostingVersionConflict(error)) setStale(true);
        throw error;
      }
    });
    if (saved) {
      setReview(undefined);
      onPosted(saved);
      toast.success(successMessage);
    }
  }

  return { review, open, close, post, stale, busy, formError };
}
