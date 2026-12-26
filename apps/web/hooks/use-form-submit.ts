'use client';

import { useCallback, useRef, useState } from 'react';

import { errorField, errorMessage } from '@/lib/api/messages';

// Submit a form once at a time. A server error is attached to its field when
// the server identified one (and that field is focused); otherwise it is shown
// as a form message near the submit action. Entered values are left intact.

export type FieldErrors = Record<string, string>;

export function useFormSubmit(fieldIdPrefix: string, fieldMap: Record<string, string> = {}) {
  const [busy, setBusy] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const running = useRef(false);

  const focusField = useCallback(
    (field: string) => {
      // The control already exists; focus it once the error state has rendered.
      window.setTimeout(() => document.getElementById(`${fieldIdPrefix}-${field}`)?.focus(), 0);
    },
    [fieldIdPrefix],
  );

  // Client-side validation: show all errors and focus the first one.
  const reject = useCallback(
    (errors: FieldErrors) => {
      setFieldErrors(errors);
      setFormError(null);
      const first = Object.keys(errors)[0];
      if (first) focusField(first);
    },
    [focusField],
  );

  const submit = useCallback(
    async <T>(action: () => Promise<T>): Promise<T | undefined> => {
      if (running.current) return undefined;
      running.current = true;
      setBusy(true);
      setFieldErrors({});
      setFormError(null);
      try {
        return await action();
      } catch (error) {
        const message = errorMessage(error);
        const serverField = errorField(error);
        const field = serverField ? (fieldMap[serverField] ?? serverField) : null;
        if (field && document.getElementById(`${fieldIdPrefix}-${field}`)) {
          setFieldErrors({ [field]: message });
          focusField(field);
        } else {
          setFormError(message);
        }
        return undefined;
      } finally {
        running.current = false;
        setBusy(false);
      }
    },
    [fieldIdPrefix, fieldMap, focusField],
  );

  const clearErrors = useCallback(() => {
    setFieldErrors({});
    setFormError(null);
  }, []);

  const clearFieldErrors = useCallback((fields: string[]) => {
    setFieldErrors(current => {
      if (!fields.some(field => field in current)) return current;
      const next = { ...current };
      for (const field of fields) delete next[field];
      return next;
    });
  }, []);

  return { busy, fieldErrors, formError, submit, reject, clearErrors, clearFieldErrors };
}
