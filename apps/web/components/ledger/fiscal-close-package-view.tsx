'use client';
import { DetailField } from '@/components/ui/field';
import { DetailActions, detailIcon } from '@/components/ui/detail';

import { SectionTabs } from '@/components/ui/section-tabs';

import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button, ButtonLink } from '@/components/ui/button';
import { DialogPresence, ConfirmDialog, Dialog } from '@/components/ui/dialog';
import { PageHeader } from '@/components/ui/page-header';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableDataButton } from '@/components/ui/table-data-link';
import { useCompanyPeriod } from '@/components/workspace/company-period-provider';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { closeApi, type ClosePackage, type EvidenceCategory, type Position } from '@/lib/api/fiscal-close';
import { errorMessage } from '@/lib/api/messages';
import { formatDate, formatDateTime } from '@/lib/format';
import { CommercialBooksDialog } from './commercial-books-dialog';
import { AdjustmentEvidence } from './adjustment-evidence';
import { categoryLabels, CloseChecksTable, ClosePagination, controlLabels, coverageLabel, digits, money } from './fiscal-close-shared';

const positionLabels: Record<keyof Position, string> = { current_assets_irr: 'دارایی جاری', noncurrent_assets_irr: 'دارایی غیرجاری', total_assets_irr: 'جمع دارایی‌ها', current_liabilities_irr: 'بدهی جاری', noncurrent_liabilities_irr: 'بدهی غیرجاری', total_liabilities_irr: 'جمع بدهی‌ها', booked_equity_irr: 'حقوق مالکانه ثبت‌شده', unclosed_result_irr: 'نتیجه بسته‌نشده', total_equity_irr: 'جمع حقوق مالکانه' };
export function FiscalClosePackageView({ year, version }: { year: number; version: number }) {
  const { company: { company_id: id }, can } = useCompany();
  const resource = useResource(`close-package:${id}:${year}:${version}`, signal => closeApi.package(id, year, version, signal));
  const [approving, setApproving] = useState(false);
  const [filing, setFiling] = useState(false);
  const form = useFormSubmit('close-package-approval');
  const row = resource.data;
  const { data: periods } = useCompanyPeriod();
  const period = periods?.periods.find(item => item.fiscal_year === year);
  const canApproveVersion = period?.is_closed && period.version === row?.period_version;
  async function approve() { if (!row) return; const saved = await form.submit(() => closeApi.approvePackage(id, year, version, row.digest)); if (saved) { resource.setData(saved); setApproving(false); } }
  return <><PageHeader icon={<FileTextIcon size={24}/>} title={`بسته پایان دوره ${digits(year)} · نسخه ${digits(version)}`}/>
    {row && !row.approval && period && !canApproveVersion && <p className="text-sm text-warning">نسخه قفل این بسته دیگر جاری نیست. تأیید نسخه جدید پس از بستن سال انجام می‌شود.</p>}
    {resource.loading ? <SkeletonRows/> : resource.error ? <ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/> : row && <PackageContents row={row} actions={<> <ButtonLink icon={detailIcon('period')} variant="ghost" href={`/companies/${id}/settings/periods/${year}`}>پایان دوره</ButtonLink>{row && !row.approval && canApproveVersion && can('reports', 'approve') && <Button icon={detailIcon('status')} variant="primary" onClick={() => setApproving(true)}>تأیید نسخه بسته</Button>}{row?.approval && can('tax', 'export') && can('journals', 'export') && <>
        <Button icon={detailIcon('edit')} onClick={() => setFiling(true)}>تکمیل قالب دفاتر تجاری</Button>
        <ButtonLink variant="soft" icon={detailIcon('download')} href={closeApi.commercialBooks(id, year, version)} download prefetch={false}>دریافت مبنای دفاتر تجاری</ButtonLink>
      </>}</>}/>}
    <DialogPresence>{filing && row && <CommercialBooksDialog row={row} onClose={() => setFiling(false)}/>}</DialogPresence>
    <DialogPresence>{approving && row && <ConfirmDialog open title="تأیید نسخه ثابت بسته پایان دوره" description={<div className="grid gap-2"><p>سال {digits(year)} · نسخه بسته {digits(version)} · نسخه قفل {digits(row.period_version)}</p><p className="text-xs break-all" dir="ltr">{row.digest}</p><p>تأیید به همین نسخه و شواهد ثبت‌شده تعلق می‌گیرد.</p></div>} confirmLabel="تأیید نسخه" busy={form.busy} error={form.formError} onCancel={() => setApproving(false)} onConfirm={approve}/>}</DialogPresence>
  </>;
}
function PackageContents({ row, actions }: { row: ClosePackage; actions: React.ReactNode }) {
  const { company: { company_id: id } } = useCompany();
  const { fiscal_year: year, version, snapshot: data } = row;
  const s = data.statements, profit = s.profit_and_loss, cash = s.cash_and_bank_rollforward;
  const [category, setCategory] = useState<EvidenceCategory | ''>(''), [account, setAccount] = useState(''), [page, setPage] = useState(0), [journal, setJournal] = useState<string | null>(null);
  const evidence = useResource(`close-package-evidence:${id}:${year}:${version}:${category}:${account}:${page}`, signal => closeApi.journals(id, year, version, category, account, page * 50, signal));
  const detail = useResource(journal ? `close-package-journal:${id}:${year}:${version}:${journal}` : null, signal => closeApi.journal(id, year, version, journal!, signal));
  const comparative = data.comparative;

  function showAccount(id: string) {
    setAccount(id);
    setCategory('');
    setPage(0);
  }

  return <><Panel className="grid gap-3"><div className="flex flex-wrap gap-2"><Badge>تولید‌شدهٔ سامانه</Badge><Badge tone={row.approval ? 'success' : 'neutral'}>{row.approval ? 'تأیید‌شده' : 'در انتظار تأیید'}</Badge><Badge>نسخه قفل {digits(row.period_version)}</Badge></div><dl className="grid grid-cols-2 gap-3"><DetailField label="دورهٔ مالی" icon={detailIcon('period')}>{formatDate(data.start_date)} تا {formatDate(data.end_date)}</DetailField><DetailField label="زمان ایجاد" icon={detailIcon('time')}>{formatDateTime(row.created_at)}</DetailField></dl><p className="text-sm text-muted">مبنای ثابت دفتر کل · ریال · نسخه تنظیمات {digits(s.settings_version)}</p>{row.approval && <p className="text-sm">زمان تأیید {formatDateTime(row.approval.approved_at)} · شناسه تأیید‌کننده <bdi className="break-all">{row.approval.approved_by}</bdi></p>}<dl className="grid gap-2 text-xs break-all"><DetailField label="اثر انگشت بسته" icon={detailIcon('fingerprint')}>{row.digest}</DetailField><DetailField label="اثر انگشت مجموعه اسناد" icon={detailIcon('fingerprint')}>{data.journal_manifest_digest}</DetailField></dl>{data.coverage_limits.map(limit => <p className="text-sm text-warning" key={limit}>{coverageLabel(limit)}</p>)}<DetailActions>{actions}</DetailActions></Panel>
    <div className="grid gap-3 sm:grid-cols-3">{[['جمع دارایی‌ها', s.financial_position.closing.total_assets_irr], ['سود یا زیان دوره', profit.profit_or_loss_irr], ['مانده نقد و بانک', cash.closing_irr]].map(([label, amount]) => <Panel key={label} className="grid gap-2"><p className="text-sm text-muted">{label}</p><p className="text-xl font-semibold tabular-nums">{money(amount)}</p></Panel>)}</div>
    <SectionTabs label="محتوای بسته پایان دوره" sections={[
      { value: "statements", label: "صورت‌های مالی", content: <>
        <Panel className="grid gap-3"><PanelTitle>صورت وضعیت مالی</PanelTitle><Table stickyFirstColumn caption="مقایسه وضعیت مالی"><THead><tr><TH>عنوان</TH><TH>ابتدای دوره</TH><TH>پایان دوره</TH>{comparative && <TH>پایان {digits(comparative.fiscal_year)}</TH>}</tr></THead><tbody>{Object.entries(positionLabels).map(([field, title]) => <TR key={field}><TD>{title}</TD><TD>{money(s.financial_position.opening[field as keyof Position])}</TD><TD>{money(s.financial_position.closing[field as keyof Position])}</TD>{comparative && <TD>{money(comparative.financial_position[field as keyof Position])}</TD>}</TR>)}</tbody></Table>{comparative && <ButtonLink className="justify-self-start" href={`/companies/${id}/settings/periods/${comparative.fiscal_year}/packages/${comparative.version}`}>بسته مقایسه‌ای · نسخه {digits(comparative.version)}</ButtonLink>}</Panel>
        <div className="grid gap-3 lg:grid-cols-2"><Panel className="grid gap-3"><PanelTitle>سود و زیان</PanelTitle><dl className="grid gap-2">{[['درآمد', profit.revenue_irr], ['بهای تمام‌شده فروش', profit.cost_of_sales_irr], ['سود ناخالص', profit.gross_profit_irr], ['خالص هزینه‌ها', profit.net_expenses_irr], ['سود یا زیان', profit.profit_or_loss_irr]].map(([label, value]) => <div key={label} className="flex justify-between gap-2 border-b border-border pb-2 text-sm"><dt>{label}</dt><dd className="tabular-nums">{money(value)}</dd></div>)}</dl></Panel><Panel className="grid gap-3"><PanelTitle>گردش حقوق مالکانه و نقد و بانک</PanelTitle><Table caption="گردش مانده‌ها"><THead><tr><TH>عنوان</TH><TH>آغاز</TH><TH>تغییر</TH><TH>پایان</TH></tr></THead><tbody>{[['حقوق مالکانه', s.equity_rollforward], ['نقد و بانک', cash]].map(([label, values]) => { const v = values as typeof cash; return <TR key={String(label)}><TD>{String(label)}</TD><TD>{money(v.opening_irr)}</TD><TD>{money(v.change_irr)}</TD><TD>{money(v.closing_irr)}</TD></TR>; })}</tbody></Table>{cash.coverage_limits.map(limit => <p className="text-sm text-warning" key={limit}>{coverageLabel(limit)}</p>)}</Panel></div>
      </> },
      { value: "trial", label: "تراز آزمایشی", content: <>
        <Panel className="grid gap-3"><PanelTitle>تراز آزمایشی ثابت</PanelTitle><Table stickyFirstColumn caption="تراز آزمایشی بسته" className="[&_table]:min-w-[850px]"><THead><tr><TH>حساب</TH><TH>اول دوره بدهکار</TH><TH>اول دوره بستانکار</TH><TH>گردش بدهکار</TH><TH>گردش بستانکار</TH><TH>پایان بدهکار</TH><TH>پایان بستانکار</TH></tr></THead><tbody>{s.trial_balance.map(line => <TR key={line.account_id} detail={() => showAccount(line.account_id)}><TD><TableDataButton onClick={() => showAccount(line.account_id)}>{line.account_code} · {line.account_title}</TableDataButton></TD>{[line.opening_debit_irr, line.opening_credit_irr, line.debit_irr, line.credit_irr, line.closing_debit_irr, line.closing_credit_irr].map((value, i) => <TD key={i}>{money(value)}</TD>)}</TR>)}</tbody></Table></Panel>
      </> },
      { value: "controls", label: "کنترل‌های اختتامیه", content: <>
        <Panel className="grid gap-3"><PanelTitle>کنترل‌ها و شواهد اختتامیه</PanelTitle>{data.close_evidence ? <><div className="flex flex-wrap gap-2"><Button variant="secondary" onClick={() => setJournal(data.close_evidence!.closing.journal_id)}>نسخه اختتامیه {digits(data.close_evidence.closing.version)}</Button>{data.close_evidence.opening && <ButtonLink href={`/companies/${id}/journals/${data.close_evidence.opening.journal_id}`}>افتتاحیه · نسخه {digits(data.close_evidence.opening.version)}</ButtonLink>}</div><CloseChecksTable checks={data.close_evidence.reconciliation.controls}/></> : <p className="text-sm text-warning">شواهد اختتامیه سیستمی در بسته وجود ندارد.</p>}</Panel>
      </> },
      { value: "cases", label: "پرونده‌های مغایرت", content: <>
        <Panel className="grid gap-3"><PanelTitle>پرونده‌های مغایرت ثبت‌شده در بسته</PanelTitle>{<Table stickyFirstColumn caption="نسخه پرونده‌های مغایرت" emptyContent={<EmptyState title="پرونده‌ای در نسخه بسته ثبت نشده است." />}><THead><tr><TH>کنترل</TH><TH>نسخه و وضعیت</TH><TH>رسیدگی</TH><TH>مسئول و زمان</TH></tr></THead><tbody>{data.discrepancies.length ? data.discrepancies.map(item => <TR key={item.case_id}><TD>{controlLabels[item.control]}<p className="text-xs text-muted">{item.description}</p></TD><TD>نسخه {digits(item.version)} <Badge>{item.status === 'resolved' ? 'رسیدگی‌شده' : 'باز'}</Badge></TD><TD>{item.note}</TD><TD className="break-all"><bdi>{item.owner_membership_id}</bdi><p>{formatDateTime(item.recorded_at)}</p></TD></TR>) : null}</tbody></Table>}</Panel>
      </> },
      { value: "locks", label: "قفل‌های دوره", content: <>
        <Panel className="grid gap-3"><PanelTitle>شواهد قفل سال و ماه‌ها</PanelTitle><Table caption="نسخه‌های قفل ثبت قطعی"><THead><tr><TH>دوره</TH><TH>نسخه</TH><TH>دلیل</TH><TH>زمان و عامل</TH></tr></THead><tbody>{[{ ...data.closing_locks.annual, month: 0 }, ...data.closing_locks.months].map(lock => <TR key={lock.month}><TD>{lock.month ? `ماه ${digits(lock.month)}` : 'سال مالی'}</TD><TD>{digits(lock.version)}</TD><TD>{lock.reason}</TD><TD className="break-all">{formatDateTime(lock.recorded_at)}<p className="text-xs text-muted"><bdi>{lock.actor_id}</bdi></p></TD></TR>)}</tbody></Table></Panel>
      </> },
      { value: "documents", label: "اسناد و تعدیلات", content: <>
        <Panel className="grid gap-3"><PanelTitle>اسناد و تعدیلات ثابت</PanelTitle><div className="flex flex-wrap gap-2">{Object.entries(data.source_counts).map(([key, count]) => <Badge key={key}>{categoryLabels[key as EvidenceCategory]} · {digits(count)}</Badge>)}</div>{account && <div className="flex flex-wrap items-center gap-2"><Badge>{s.trial_balance.find(line => line.account_id === account)?.account_title ?? 'حساب انتخاب‌شده'}</Badge><Button variant="soft" onClick={() => { setAccount(''); setPage(0); }}>نمایش اسناد همه حساب‌ها</Button></div>}{evidence.loading ? <SkeletonRows/> : evidence.error ? <ErrorState message={errorMessage(evidence.error)} action={<Button onClick={evidence.reload}>تلاش مجدد</Button>}/> : <Table stickyFirstColumn caption="اسناد ثابت بسته" serverFilters={{ 1: { value: category ? categoryLabels[category] : '', options: Object.values(categoryLabels), onChange: value => { setCategory((Object.entries(categoryLabels).find(([, label]) => label === value)?.[0] ?? '') as EvidenceCategory | ''); setPage(0); } } }} className="[&_table]:min-w-[570px]" emptyContent={<EmptyState icon={<FileTextIcon size={40}/>} title="سندی مطابق محدوده یافت نشد"/>}><THead><tr><TH>سند</TH><TH>نوع</TH><TH>تاریخ</TH><TH>شرح</TH></tr></THead><tbody>{evidence.data?.length ? evidence.data.map(item => <TR key={item.journal_id} detail={() => setJournal(item.journal_id)}><TD><TableDataButton onClick={() => setJournal(item.journal_id)}>{item.number ?? 'سند'} · نسخه {digits(item.version)}</TableDataButton></TD><TD>{categoryLabels[item.category]}</TD><TD>{formatDate(item.document_date)}</TD><TD>{item.description}</TD></TR>) : null}</tbody></Table>}<ClosePagination page={page} setPage={setPage} length={evidence.data?.length ?? 0}/></Panel>
      </> }
    ]}/>
    <DialogPresence>{journal && <Dialog open placement="end" size="lg" title="نسخه ثابت سند در بسته" onClose={() => setJournal(null)}>{detail.loading ? <SkeletonRows/> : detail.error ? <ErrorState message={errorMessage(detail.error)}/> : detail.data && <div className="grid gap-3"><p className="text-sm">{detail.data.number} · نسخه {digits(detail.data.version)} · {formatDate(detail.data.document_date)}</p><p className="text-sm">{detail.data.description}</p><p className="text-xs break-all" dir="ltr">{detail.data.digest}</p>{detail.data.adjustment && <AdjustmentEvidence evidence={detail.data.adjustment}/>}<Table caption="ردیف‌های نسخه ثابت"><THead><tr><TH>حساب</TH><TH>بدهکار</TH><TH>بستانکار</TH><TH>شرح</TH></tr></THead><tbody>{detail.data.lines.map(line => <TR key={line.position}><TD>{line.account_code} · {line.account_title}</TD><TD>{line.side === 'debit' ? money(line.amount_irr) : '—'}</TD><TD>{line.side === 'credit' ? money(line.amount_irr) : '—'}</TD><TD>{line.description}</TD></TR>)}</tbody></Table>{detail.data.posted_at && <p className="text-sm">ثبت قطعی {formatDateTime(detail.data.posted_at)}</p>}<ButtonLink className="justify-self-start" href={`/companies/${id}/journals/${journal}`}>مشاهده سند در دفتر</ButtonLink></div>}</Dialog>}</DialogPresence>
  </>;
}
