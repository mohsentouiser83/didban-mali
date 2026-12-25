'use client';

import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Button, ButtonLink } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { errorMessage } from '@/lib/api/messages';
import { canBuyServices, invoiceTypes, type InvoiceType } from '@/lib/trade-navigation';
import { DirectInvoiceEditor } from './direct-invoice-editor';
import { orderIcons } from './order-icons';
import { ServiceInvoiceEditor } from './service-invoice-view';

type EditorKind = InvoiceType | 'services';

export function InvoiceEditor({ initial }: { initial?: EditorKind }) {
  const { company: { company_id: id }, can, access, loading, error, reload } = useCompany();
  const query = useSearchParams();
  const [selected, setSelected] = useState(initial ?? query.get('type'));
  const [busy, setBusy] = useState(false);
  const options = invoiceTypes(can);
  const services = canBuyServices(can);
  const type = options.find(item => item.value === (selected === 'services' ? 'purchase' : selected))?.value ?? options[0]?.value;
  const active = services && type === 'purchase' && selected === 'services' ? 'services' : type;
  const [visited, setVisited] = useState<EditorKind[]>([]);
  if (!access && loading) return <SkeletonRows />;
  if (!access) return <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} />;
  if (!active) return <EmptyState title="مجوز ثبت فاکتور یا پیش‌فاکتور ندارید." />;
  const back = type === 'quote' ? 'sales/quotes' : 'trade/invoices';
  const canList = type === 'quote' || can('purchasing', 'view') || can('sales', 'view');
  const allowed: EditorKind[] = options.map(option => option.value);
  if (services) allowed.push('services');

  function select(next: EditorKind) {
    if (busy) return;
    if (!visited.includes(active)) setVisited([...visited, active]);
    setSelected(next);
  }

  return <>
    <PageHeader icon={type === 'purchase' ? <orderIcons.purchase size={24} /> : <orderIcons.sale size={24} />}
      title={type === 'quote' ? 'پیش‌فاکتور جدید' : 'فاکتور جدید'}
      actions={canList && <ButtonLink href={`/companies/${id}/${back}`}>فهرست {type === 'quote' ? 'پیش‌فاکتورها' : 'فاکتورها'}</ButtonLink>} />
    <Panel className="grid gap-3 md:grid-cols-2">
      <SelectField id="invoice-type" label="نوع سند" options={options} value={type} required
        disabled={busy || options.length === 1} onChange={event => {
          const next = options.find(option => option.value === event.target.value);
          if (next) select(next.value);
        }} />
      {type === 'purchase' && services && <SelectField id="invoice-subject" label="نوع خرید" required
        value={active} disabled={busy} options={[{ value: 'purchase', label: 'کالا' }, { value: 'services', label: 'خدمات' }]}
        onChange={event => select(event.target.value === 'services' ? 'services' : 'purchase')} />}
    </Panel>
    {allowed.filter(kind => kind === active || visited.includes(kind)).map(kind =>
      <div key={kind} hidden={kind !== active} className="min-w-0 space-y-4">
        {kind === 'services' ? <ServiceInvoiceEditor onBusy={setBusy} />
          : <DirectInvoiceEditor kind={kind} onBusy={setBusy} />}
      </div>)}
  </>;
}
