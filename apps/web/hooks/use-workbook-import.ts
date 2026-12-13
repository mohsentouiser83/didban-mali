'use client';

import { useEffect, useState } from 'react';

import { useResource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import { workbooksApi, type WorkbookImport, type WorkbookKind } from '@/lib/api/workbooks';

export function useWorkbookImport(companyId: string, kind: WorkbookKind) {
  const [submitted, setSubmitted] = useState<WorkbookImport>();
  const id = submitted?.id;
  const { data, error, loading, reload } = useResource(
    id ? `workbook:${companyId}:${kind}:${id}` : null,
    (signal) => workbooksApi.get(companyId, kind, id!, signal),
  );
  const item = data && submitted && data.version >= submitted.version ? data : submitted;
  const status = item?.status;
  const denied = isApiError(error) && [401, 403, 404].includes(error.status);

  useEffect(() => {
    if (status !== 'processing' || loading || denied) return;
    const timer = window.setTimeout(reload, 1400);
    return () => window.clearTimeout(timer);
  }, [status, loading, denied, reload]);

  return { item, error, denied, setSubmitted };
}
