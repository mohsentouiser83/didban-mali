import { FileArrowDownIcon } from '@phosphor-icons/react';

import { ButtonLink } from './button';

export function WorkbookExportLink({ companyId, kind, dimension, filters }: {
  companyId: string;
  kind: string;
  dimension?: string;
  filters?: Readonly<Record<string, string | number | undefined>>;
}) {
  const path = `/api/companies/${encodeURIComponent(companyId)}/exports/${encodeURIComponent(kind)}`;
  const query = new URLSearchParams();
  if (dimension) query.set('dimension', dimension);
  for (const [field, value] of Object.entries(filters ?? {})) {
    if (value !== undefined) query.set(field, String(value));
  }
  return <TableDownloadLinks path={path} query={query} />;
}

export function TableDownloadLinks({ path, query }: { path: string; query?: URLSearchParams }) {
  const pdfQuery = new URLSearchParams(query);
  pdfQuery.set('format', 'pdf');
  return (
    <>
      <ButtonLink href={`${path}${query?.size ? `?${query}` : ''}`}
        download prefetch={false} icon={<FileArrowDownIcon size={18} aria-hidden />}>
        دریافت اکسل
      </ButtonLink>
      <ButtonLink href={`${path}?${pdfQuery}`}
        download prefetch={false} icon={<FileArrowDownIcon size={18} aria-hidden />}>
        دریافت <bdi dir="ltr">PDF</bdi>
      </ButtonLink>
    </>
  );
}
