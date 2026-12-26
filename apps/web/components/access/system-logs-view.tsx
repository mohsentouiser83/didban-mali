'use client';

import { RefreshIcon as ArrowClockwiseIcon } from '@solar-icons/react/linear/refresh';
import { AltArrowLeftIcon as CaretLeftIcon } from '@solar-icons/react/linear/alt-arrow-left';
import { AltArrowRightIcon as CaretRightIcon } from '@solar-icons/react/linear/alt-arrow-right';
import { HistoryIcon as ClockCounterClockwiseIcon } from '@solar-icons/react/line-duotone/history';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { logChannels, systemLogsPath, useSystemLogs } from '@/hooks/use-system-logs';
import { eventLabel } from '@/lib/access-labels';
import { errorMessage } from '@/lib/api/messages';
import { formatDateTime } from '@/lib/format';

function statusLabel(status: number) {
  if (status >= 500) return 'خطای سامانه';
  if (status >= 400) return 'ناموفق';
  if (status >= 300) return 'تغییر مسیر';
  return 'موفق';
}

export function SystemLogsView() {
  const logs = useSystemLogs();
  const { data, error, loading } = logs.result;
  return (
    <>
      <PageHeader
        icon={<ClockCounterClockwiseIcon size={24} />}
        title="لاگ‌های سامانه"
        description="فعالیت کاربران و نتیجهٔ درخواست‌ها در همهٔ شرکت‌ها"
        actions={<Button variant="secondary" busy={loading} busyLabel="در حال به‌روزرسانی"
          icon={<ArrowClockwiseIcon size={18} aria-hidden />} onClick={logs.refresh}>به‌روزرسانی</Button>}
      />
      <Panel aria-label="فعالیت کاربران سامانه" aria-busy={loading} className="flex min-w-0 flex-col gap-4">
        {error ? <ErrorState message={errorMessage(error)}
          action={<Button variant="secondary" onClick={logs.result.reload}>تلاش دوباره</Button>} /> : null}
        <Table caption="فعالیت کاربران سامانه" stickyFirstColumn
          serverSearch={logs.serverSearch} serverFilters={logs.serverFilters}
          actions={<TableDownloadLinks path={`${systemLogsPath}/export`} query={logs.filters} />}
          emptyContent={loading ? <SkeletonRows rows={5} /> : error ? <span /> : <EmptyState
            title={logs.filtered ? 'رویدادی مطابق فیلترها یافت نشد' : 'هنوز رویدادی ثبت نشده است'} />}>
          <THead>
            <tr>
              <TH type="date">زمان</TH>
              <TH type="text">کاربر</TH>
              <TH type="text">شرکت</TH>
              <TH>کانال</TH>
              <TH type="text">عملیات</TH>
              <TH>روش</TH>
              <TH type="amount">کد پاسخ</TH>
            </tr>
          </THead>
          <tbody>
            {(data?.rows ?? []).map((row) => (
              <TR key={row.id}>
                <TD className="whitespace-nowrap">
                  <time dateTime={row.created_at}>{formatDateTime(row.created_at)}</time>
                </TD>
                <TD>{row.actor_email
                  ? <bdi dir="ltr" className="font-mono">{row.actor_email}</bdi>
                  : row.channel === 'system' ? 'سامانه' : 'شناسایی‌نشده'}</TD>
                <TD className="whitespace-nowrap">{row.company_name ?? 'نصب'}</TD>
                <TD>{logChannels[row.channel]}</TD>
                <TD className="min-w-56">
                  {row.method ? <bdi dir="ltr" className="break-all font-mono text-xs">{row.operation}</bdi> : eventLabel(row.operation)}
                </TD>
                <TD className="font-mono">{row.method ?? '—'}</TD>
                <TD value={row.status_code?.toString()}>{row.status_code === null ? '—' : (
                  <Badge tone={row.status_code >= 500 ? 'danger' : row.status_code >= 400 ? 'warning' : 'success'}>
                    {statusLabel(row.status_code)} · {row.status_code.toLocaleString('fa-IR', { useGrouping: false })}
                  </Badge>
                )}</TD>
              </TR>
            ))}
          </tbody>
        </Table>
        {(logs.page > 1 || data?.next) && (
          <nav aria-label="صفحه‌بندی لاگ‌های سامانه" className="flex items-center justify-center gap-3">
            <Button variant="ghost" aria-label="صفحه قبل" onClick={logs.previous} disabled={loading || logs.page === 1}
              icon={<CaretRightIcon size={18} aria-hidden />} />
            <span className="text-sm text-muted">صفحهٔ {logs.page.toLocaleString('fa-IR')}</span>
            <Button variant="ghost" aria-label="صفحه بعد" onClick={logs.next} disabled={loading || !data?.next}
              icon={<CaretLeftIcon size={18} aria-hidden />} />
          </nav>
        )}
      </Panel>
    </>
  );
}
