'use client';

import { useState, type ReactNode } from 'react';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { AltArrowLeftIcon as CaretLeftIcon } from '@solar-icons/react/linear/alt-arrow-left';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DetailIdentity, DetailFields, type DetailValue } from '@/components/ui/detail';
import { Dialog } from '@/components/ui/dialog';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { DocumentEntryLayout } from '@/components/ui/document-entry';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import type { Journal, JournalLine } from '@/lib/api/journals';
import { formatDate, formatDateTime, toPersianDigits } from '@/lib/format';
import { formatJournalAmount, kindLabel, unitLabel } from '@/lib/journal-format';

import { JournalBalance, JournalSummary } from './journal-summary';

export function JournalDocument({ journal, typeLabel = kindLabel[journal.kind], details, evidence }: {
  journal: Journal;
  typeLabel?: string;
  details?: ReactNode;
  evidence?: ReactNode;
}) {
  const { company, can } = useCompany();
  const id = company.company_id;
  const branches = useResource(journal.branch_id && can('branches', 'view') ? `branches:${id}` : null,
    signal => accessApi.listBranches(id, { signal }));
  const branch = branches.data?.find(item => item.id === journal.branch_id)?.name;
  const posted = journal.status === 'posted';
  const number = journal.number ?? journal.provisional_number;
  const version = toPersianDigits(String(journal.version));
  const fields: DetailValue[] = [
    ['شماره سند', <bdi key="number" dir="ltr" className="font-mono">{number}</bdi>, 'reference'],
    ['نوع سند', typeLabel, 'type'],
    ['سال مالی', toPersianDigits(String(journal.fiscal_year)), 'period'],
    ['تاریخ سند', formatDate(journal.document_date), 'date'],
    ['نسخه', version, 'version'],
  ];
  if (journal.currency_code && journal.rate_irr && journal.rate_effective_date) {
    fields.push(
      ['ارز سند', journal.currency_code, 'type'],
      ['نرخ تبدیل', `${formatJournalAmount(journal.rate_irr, 'IRR')} ریال`, 'amount'],
      ['تاریخ نرخ', formatDate(journal.rate_effective_date), 'date'],
      ['منبع نرخ', journal.rate_source ?? 'نامشخص', 'source'],
      ['نسخهٔ نرخ', toPersianDigits(String(journal.rate_version)), 'version'],
    );
    if (journal.rate_confirmed_at) fields.push(['زمان تأیید نرخ', formatDateTime(journal.rate_confirmed_at), 'time']);
  }
  if (journal.posted_at) fields.push(['زمان ثبت قطعی', formatDateTime(journal.posted_at), 'time']);
  if (journal.source_number) fields.push(['سند مبنا', <bdi key="source" dir="ltr">{journal.source_number}</bdi>, 'source']);
  return (
    <DocumentEntryLayout summaryLabel="خلاصهٔ سند" summary={
      <JournalSummary debit={journal.total_debit_irr} credit={journal.total_credit_irr} unit={journal.display_unit} />
    }>
      <Panel className="grid min-w-0 gap-3 @container">
        <DetailIdentity reference={journal.number ?? `${number.slice(0, 10)}…`}
          status={<Badge tone={posted ? 'success' : 'neutral'}>{posted ? 'ثبت قطعی' : 'پیش‌نویس'}</Badge>}
          title={journal.description || typeLabel} date={formatDate(journal.document_date)} version={version}
          location={<span className="inline-flex items-center gap-1.5"><BuildingsIcon size={18} />
            {journal.branch_id ? branch ?? 'نامشخص' : 'شعبه مرکزی'}
          </span>} />
        <DetailFields fields={fields} className="border-t border-border pt-3 sm:grid-cols-2 @min-[34rem]:grid-cols-3" />
        {details}
      </Panel>
      <Panel className="grid min-w-0 gap-3">
        <PanelTitle>ردیف‌ها ({toPersianDigits(String(journal.lines.length))})</PanelTitle>
        <Lines key={journal.version} journal={journal} />
        {journal.replacement && <section className="space-y-4 border-t border-border pt-4">
          <h2 className="font-medium">سند جایگزین</h2>
          {journal.replacement.description && <p className="whitespace-pre-wrap wrap-anywhere">{journal.replacement.description}</p>}
          <Lines key={`replacement-${journal.version}`} journal={journal} replacement={journal.replacement} />
        </section>}
      </Panel>
      {evidence && <Panel className="min-w-0">{evidence}</Panel>}
    </DocumentEntryLayout>
  );
}

function Lines({ journal, replacement }: { journal: Journal; replacement?: NonNullable<Journal['replacement']> }) {
  const entry = replacement ?? journal;
  const caption = replacement ? 'ردیف‌های سند جایگزین' : 'ردیف‌های سند';
  const { company, can } = useCompany();
  const [selected, select] = useState<JournalLine>();
  const unit = unitLabel[journal.display_unit];
  const amount = (value: string) => formatJournalAmount(value, journal.display_unit);
  const side = (line: JournalLine) => line.side === 'debit' ? 'بدهکار' : 'بستانکار';
  const fields: DetailValue[] = [];
  if (selected) {
    fields.push(['حساب معین', selected.account_title, 'account'], ['کد حساب', <bdi key="code" dir="ltr" className="font-mono">{selected.account_code}</bdi>, 'reference'],
      [side(selected), `${amount(selected.amount_irr)} ${unit}`, 'amount']);
    if (selected.amount_currency) fields.push(['مبلغ ارزی', `${formatJournalAmount(selected.amount_currency, 'IRR')} ${selected.currency_code}`, 'amount']);
    else if (selected.unit === 'toman') fields.push(['مبلغ ورودی', `${formatJournalAmount(selected.amount, 'IRR')} تومان`, 'amount']);
    if (selected.description) fields.push(['شرح ردیف', selected.description, 'note']);
    if (selected.project_label) fields.push(['پروژه', selected.project_label, 'work']);
    if (selected.cost_center_label) fields.push(['مرکز هزینه', selected.cost_center_label, 'group']);
    if (selected.detail1_label) fields.push(['تفصیلی اول', selected.detail1_label, 'person']);
    if (selected.detail2_label) fields.push(['تفصیلی دوم', selected.detail2_label, 'person']);
    if (selected.sales_channel_label) fields.push(['کانال فروش', selected.sales_channel_label, 'sales']);
  }
  return <>
    <Table caption={caption} searchScope="all" actions={!replacement && can('journals', 'export') &&
      <TableDownloadLinks label="ردیف‌های سند" path={`/api/companies/${company.company_id}/exports/journals/${journal.id}/lines`}
        query={new URLSearchParams({ version: String(journal.version) })} />}>
      <THead><tr>
        <TH>حساب معین</TH>
        <TH type="amount" className="text-analytical max-sm:hidden">بدهکار ({unit})</TH>
        <TH type="amount" className="text-primary max-sm:hidden">بستانکار ({unit})</TH>
        <TH className="max-md:hidden">شرح و تخصیص</TH>
      </tr></THead>
      <tbody>{entry.lines.map(line => {
        const info = [line.amount_currency && `${formatJournalAmount(line.amount_currency, 'IRR')} ${line.currency_code}`,
          line.description !== entry.description && line.description, line.detail1_label, line.detail2_label, line.project_label, line.cost_center_label, line.sales_channel_label].filter(Boolean);
        const debit = line.side === 'debit';
        return <TR key={line.position} detail={() => select(line)}>
          <TD className="sm:min-w-48">
            <Button variant="ghost" className="w-full justify-between px-0 text-start" onClick={() => select(line)}>
              <span className="grid gap-1"><span>{line.account_title}</span><bdi dir="ltr" className="w-fit font-mono text-xs font-normal text-muted">{line.account_code}</bdi></span>
              <CaretLeftIcon size={16} className="shrink-0" />
            </Button>
            <div className="mt-1 flex items-center justify-between text-sm sm:hidden">
              <span className="text-muted">{side(line)}</span><bdi>{amount(line.amount_irr)} {unit}</bdi>
            </div>
          </TD>
          <TD className="text-end font-medium text-analytical max-sm:hidden">{debit ? amount(line.amount_irr) : '—'}</TD>
          <TD className="text-end font-medium text-primary max-sm:hidden">{!debit ? amount(line.amount_irr) : '—'}</TD>
          <TD className="text-sm leading-6 text-muted max-md:hidden">{info.length ? info.map((label, index) => <p key={index}>{label}</p>) : '—'}</TD>
        </TR>;
      })}</tbody>
    </Table>
    {replacement && <JournalBalance debit={entry.total_debit_irr} credit={entry.total_credit_irr} unit={journal.display_unit} />}
    <Dialog open={Boolean(selected)} onClose={() => select(undefined)} icon={<BankIcon size={20} />} title={`ردیف ${toPersianDigits(String(selected?.position ?? ''))}`} placement="end">
      <DetailFields fields={fields} className="sm:grid-cols-2" />
    </Dialog>
  </>;
}
