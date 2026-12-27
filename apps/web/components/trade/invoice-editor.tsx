'use client';

import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { ViewTabs } from '@/components/ui/selection';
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
  const requested = initial ?? query.get('type') ?? invoiceTypes(can)[0]?.value;
  const [selected, setSelected] = useState(requested);
  const [busy, setBusy] = useState(false);
  const [visited, setVisited] = useState<EditorKind[]>([]);
  if (!access && loading) return <SkeletonRows />;
  if (!access) return <ErrorState message={errorMessage(error)} action={<Button onClick={reload}>تلاش مجدد</Button>} />;

  if (requested === 'quote') {
    if (!can('sales_quotes', 'view') || !can('sales_quotes', 'create')) {
      return <EmptyState title="مجوز ثبت پیش‌فاکتور ندارید." />;
    }
    const Icon = orderIcons.sale;
    return <DirectInvoiceEditor kind="quote" onBusy={setBusy} layout={{
      title: 'پیش‌فاکتور جدید', icon: <Icon size={24} />, back: `/companies/${id}/sales/quotes`, tabs: null,
    }} />;
  }
  const options: { value: Exclude<EditorKind, 'quote'>; label: string }[] = [];
  for (const option of invoiceTypes(can)) {
    if (option.value !== (requested === 'services' ? 'purchase' : requested)) continue;
    if (option.value === 'purchase') {
      options.push(option);
      if (canBuyServices(can)) options.push({ value: 'services', label: 'خرید خدمات' });
    } else {
      options.push(option);
    }
  }
  const active = options.find(item => item.value === selected)?.value ?? options[0]?.value;
  if (!active) return <EmptyState title="مجوز ثبت فاکتور ندارید." />;
  const sale = active === 'sale';
  const back = can(sale ? 'sales' : 'purchasing', 'view')
    ? `/companies/${id}/${sale ? 'sales' : 'purchases'}/invoices` : undefined;
  const typeField = options.length > 1 && <ViewTabs label="نوع سند" value={active}
    options={options} disabled={busy} onChange={value => {
      if (busy) return;
      setVisited(current => current.includes(active) ? current : [...current, active]);
      setSelected(value);
    }} />;

  return <>{options.filter(option => option.value === active || visited.includes(option.value)).map(({ value: kind, label }) => {
    const Icon = orderIcons[kind === 'purchase' || kind === 'services' ? 'purchase' : 'sale'];
    const layout = { title: `فاکتور ${label}`, icon: <Icon size={24} />, back,
      tabs: kind === active && typeField };
    return <div key={kind} hidden={kind !== active} className="min-w-0">
      {kind === 'services' ? <ServiceInvoiceEditor onBusy={setBusy} layout={layout} />
        : <DirectInvoiceEditor kind={kind} onBusy={setBusy} layout={layout} />}
    </div>;
  })}</>;
}
