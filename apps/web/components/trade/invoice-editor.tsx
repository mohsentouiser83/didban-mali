'use client';

import { useLayoutEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Button } from '@/components/ui/button';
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
  const [visited, setVisited] = useState<EditorKind[]>([]);
  useLayoutEffect(() => {
    if (visited.length) document.getElementById('invoice-type')?.focus({ preventScroll: true });
  }, [selected, visited]);
  if (!access && loading) return <SkeletonRows />;
  if (!access) return <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} />;

  const options: { value: EditorKind; label: string }[] = [];
  for (const option of invoiceTypes(can)) {
    if (option.value === 'purchase') {
      options.push({ value: 'purchase', label: 'خرید کالا و دارایی' });
      if (canBuyServices(can)) options.push({ value: 'services', label: 'خرید خدمات' });
    } else {
      options.push(option);
    }
  }
  const active = options.find(item => item.value === selected)?.value ?? options[0]?.value;
  if (!active) return <EmptyState title="مجوز ثبت فاکتور یا پیش‌فاکتور ندارید." />;
  const canList = active === 'quote' || can('purchasing', 'view') || can('sales', 'view');
  const back = canList ? `/companies/${id}/${active === 'quote' ? 'sales/quotes' : 'trade/invoices'}` : undefined;
  const typeField = options.length > 1 && <SelectField id="invoice-type" label="نوع سند" value={active}
    options={options} disabled={busy} onChange={event => {
      if (busy) return;
      setVisited(current => current.includes(active) ? current : [...current, active]);
      setSelected(event.target.value);
    }} />;

  return <>{options.filter(option => option.value === active || visited.includes(option.value)).map(({ value: kind, label }) => {
    const Icon = orderIcons[kind === 'purchase' || kind === 'services' ? 'purchase' : 'sale'];
    const layout = { title: kind === 'quote' ? 'پیش‌فاکتور جدید' : `فاکتور ${label}`, icon: <Icon size={24} />, back,
      tabs: kind === active && typeField };
    return <div key={kind} hidden={kind !== active} className="min-w-0">
      {kind === 'services' ? <ServiceInvoiceEditor onBusy={setBusy} layout={layout} />
        : <DirectInvoiceEditor kind={kind} onBusy={setBusy} layout={layout} />}
    </div>;
  })}</>;
}
