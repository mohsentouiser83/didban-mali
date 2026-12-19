'use client';
import { Button,ButtonLink } from '@/components/ui/button';
import { Panel,PanelTitle } from '@/components/ui/panel';
import { ErrorState,SkeletonRows } from '@/components/ui/states';
import { Table,TH,TD,THead,TR } from '@/components/ui/table';
import { useResource } from '@/hooks/use-resource';
import { taxApi } from '@/lib/api/tax';
import { errorMessage } from '@/lib/api/messages';
import type { TradeDocument,TradeDocumentScope } from '@/lib/api/trade-documents';
import { toPersianDigits } from '@/lib/format';
import { money,percent,treatmentLabels } from './tax-shared';

const bases={invoice_prices:'قیمت‌های فاکتور',prepared_invoice_lines:'اقلام پیش‌نویس سند',posted_invoice_lines:'اقلام ثبت قطعی سند'};
export function InvoiceVatPanel({scope,invoice,revision}:{scope:TradeDocumentScope;invoice:TradeDocument;revision:number}){
  const {companyId:id,kind,orderId}=scope;
  const resource=useResource(`invoice-vat:${id}:${kind}:${invoice.id}:${invoice.version}:${invoice.status}:${revision}`,signal=>taxApi.preview(id,kind,orderId,invoice.id,signal));
  const row=resource.data;
  return <Panel className="grid gap-3"><div className="flex flex-wrap justify-between gap-2"><PanelTitle>بررسی مالیات ارزش افزوده اقلام فاکتور</PanelTitle><div className="flex gap-2 flex-wrap"><Button variant="secondary" onClick={resource.reload}>به‌روزرسانی</Button><ButtonLink href={`/companies/${id}/tax/rates`}>قواعد مالیاتی</ButtonLink></div></div>
    {resource.loading?<SkeletonRows/>:resource.error?<ErrorState message={errorMessage(resource.error)} action={<Button onClick={resource.reload}>تلاش مجدد</Button>}/>:row&&<>
    <p className="text-sm text-muted">مبنای بررسی {bases[row.basis]} {row.journal_version!=null&&`· نسخه ${toPersianDigits(String(row.journal_version))}`}</p>
    <dl className="grid gap-3 sm:grid-cols-3">{[['مبنای مبلغ',row.basis_irr],['مالیات محاسبه‌شده',row.calculated_vat_irr],['مالیات اقلام دارای قاعده',row.covered_vat_irr]].map(([label,value])=><div key={label} className="rounded-control bg-canvas p-3"><dt className="text-sm text-muted">{label}</dt><dd className="font-medium">{money(value)}</dd></div>)}</dl>
    {row.calculated_vat_irr===null&&<p className="rounded-control bg-warning-soft p-3 text-warning text-sm">برای محاسبه کامل مالیات، قواعد معتبر همه اقلام لازم است.</p>}{row.fractional_rial&&<p className="rounded-control bg-warning-soft p-3 text-warning text-sm">محاسبه شامل کسری ریال است و نیاز به بررسی دارد.</p>}
    <Table stickyFirstColumn caption="مالیات اقلام صورت‌حساب" className="[&_table]:min-w-[650px]"><THead><tr><TH>کالا</TH><TH>مبنای مالیات</TH><TH>قاعده</TH><TH>نرخ و نسخه</TH><TH>مالیات محاسبه‌شده</TH></tr></THead><tbody>{row.lines.map(line=><TR key={line.line_id}><TD>{invoice.lines.find(item=>item.id===line.line_id)?.item_name??'—'}</TD><TD>{money(line.basis_irr)}</TD><TD>{line.treatment?treatmentLabels[line.treatment]:'فاقد قاعده'}</TD><TD>{percent(line.rate_percent)}{line.rule_version!=null&&<p className="text-xs text-muted">نسخه {toPersianDigits(String(line.rule_version))}</p>}</TD><TD>{money(line.calculated_vat_irr)}</TD></TR>)}</tbody></Table></>}</Panel>;
}
