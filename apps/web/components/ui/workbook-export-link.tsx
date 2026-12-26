'use client';

import { DownloadMinimalisticIcon as DownloadSimpleIcon } from '@solar-icons/react/linear/download-minimalistic';
import { FileTypeIcon as FilePdfIcon } from '@solar-icons/react/line-duotone/file-type';
import { FileSpreadsheetIcon as FileXlsIcon } from '@solar-icons/react/line-duotone/file-spreadsheet';
import { FileTextIcon as FileCsvIcon } from '@solar-icons/react/line-duotone/file-text';

import { useState } from 'react';
import { ButtonLink } from './button';
import { OverlayPresence } from './overlay-presence';
import { Popover } from './popover';
import { TableToolButton, useTableExchangeScope } from './table-tools';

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

export function TableDownloadLinks({ path, query, label }: { path: string; query?: URLSearchParams; label?: string }) {
  const pdfQuery = new URLSearchParams(query);
  pdfQuery.set('format', 'pdf');
  return <TableDownloadMenu label={label} options={[
    { format: 'xlsx', href: `${path}${query?.size ? `?${query}` : ''}` },
    { format: 'pdf', href: `${path}?${pdfQuery}` },
  ]} />;
}

const formats = {
  xlsx: { label: 'اکسل', Icon: FileXlsIcon },
  pdf: { label: 'PDF', Icon: FilePdfIcon },
  csv: { label: 'CSV', Icon: FileCsvIcon },
};

export function TableDownloadMenu({ options, label }: { options: { format: keyof typeof formats; href: string }[]; label?: string }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const localFiltered = useTableExchangeScope()?.localFiltered;
  const title = `خروجی${label ? ` ${label}` : ' جدول'}`;
  return <>
    <TableToolButton label={title} aria-haspopup="dialog" aria-expanded={!!anchor} icon={<DownloadSimpleIcon size={18} aria-hidden />} onClick={event => setAnchor(anchor ? null : event.currentTarget)} />
    <OverlayPresence>{anchor && <Popover anchor={anchor} title={title} onClose={() => setAnchor(null)}>
      <div className="grid gap-2">
        {localFiltered ? <p className="text-sm text-warning">فیلتر‌های محلی ستون‌ها در خروجی سرور اعمال نمی‌شوند. فایل شامل همهٔ نتایج محدوده گزارش است.</p> : null}
        {options.map(({ format, href }) => { const { label, Icon } = formats[format]; return <ButtonLink key={format} href={href} download prefetch={false} icon={<Icon size={18} aria-hidden />}>{label}</ButtonLink>; })}
      </div>
    </Popover>}</OverlayPresence>
  </>;
}
