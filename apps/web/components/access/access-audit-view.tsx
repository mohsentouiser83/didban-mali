'use client';

import { ArrowClockwiseIcon } from '@phosphor-icons/react/dist/csr/ArrowClockwise';
import { ClockCounterClockwiseIcon } from '@phosphor-icons/react/dist/csr/ClockCounterClockwise';

import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { eventLabel } from '@/lib/access-labels';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import { auditSummary } from '@/lib/audit-summary';
import { formatDateTime } from '@/lib/format';

const LIMIT = 200;

export function AccessAuditView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const events = useResource(`access-audit:${companyId}`, (signal) =>
    accessApi.accessAudit(companyId, { signal, limit: LIMIT }),
  );

  return (
    <>
      <PageHeader
        icon={<ClockCounterClockwiseIcon size={24} weight="duotone" />}
        title="سابقهٔ تغییر دسترسی"
        description="چه کسی، چه زمانی، عضویت یا مجوز چه کسی را تغییر داد"
        actions={
          <Button
            variant="secondary"
            busy={events.loading && events.data !== undefined}
            busyLabel="در حال به‌روزرسانی"
            icon={<ArrowClockwiseIcon size={18} aria-hidden />}
            onClick={events.reload}
          >
            به‌روزرسانی
          </Button>
        }
      />
      <TableToolbarScope><Panel aria-label="رویداد‌های دسترسی" className="flex flex-col gap-4">
        {can('members', 'export') ? (
          <TableExchange><WorkbookExportLink companyId={companyId} kind="access-audit" /></TableExchange>
        ) : null}
        {events.data === undefined && events.loading ? (
          <SkeletonRows rows={5} />
        ) : events.data === undefined ? (
          <ErrorState
            message={errorMessage(events.error)}
            action={
              <Button variant="secondary" onClick={events.reload}>
                تلاش دوباره
              </Button>
            }
          />
        ) : (
          <>
            <Table emptyContent={<EmptyState icon={<ClockCounterClockwiseIcon size={40} weight="duotone" />} title="هنوز رویدادی ثبت نشده است" />} stickyFirstColumn caption="رویداد‌های دسترسی این شرکت، از تازه‌ترین">
              <THead>
                <tr>
                  <TH>زمان</TH>
                  <TH>رویداد</TH>
                  <TH>انجام‌دهنده</TH>
                  <TH>عضو</TH>
                  <TH>تغییر</TH>
                </tr>
              </THead>
              <tbody>
                {events.data.map((event) => (
                  <TR key={event.event_id}>
                    <TD className="whitespace-nowrap">
                      <time dateTime={event.created_at}>{formatDateTime(event.created_at)}</time>
                    </TD>
                    <TD className="whitespace-nowrap font-medium">{eventLabel(event.event)}</TD>
                    <TD>
                      {event.actor_email ? <span dir="ltr">{event.actor_email}</span> : <span className="text-muted">سامانه</span>}
                    </TD>
                    <TD>{event.subject_email ? <span dir="ltr">{event.subject_email}</span> : <span className="text-muted">—</span>}</TD>
                    <TD className="min-w-56 text-xs leading-6">{auditSummary(event) ?? <span className="text-muted">—</span>}</TD>
                  </TR>
                ))}
              </tbody>
            </Table>
            {events.data.length >= LIMIT ? (
              <p className="mt-3 text-xs text-muted">
                {LIMIT.toLocaleString('fa-IR')} رویداد تازه‌تر نمایش داده شده است؛ رویداد‌های قدیمی‌تر محفوظ‌اند.
              </p>
            ) : null}
          </>
        )}
      </Panel></TableToolbarScope>
    </>
  );
}
