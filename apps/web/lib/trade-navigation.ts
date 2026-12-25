import type { OrderKind } from './api/trade-orders';

type Can = (module: string, action: string) => boolean;
export type InvoiceType = OrderKind | 'quote';
export type RegisterSource = { kind: OrderKind; services: boolean };

export function invoiceTypes(can: Can) {
  const options: { value: InvoiceType; label: string }[] = [];
  if (can('purchasing', 'create')) options.push({ value: 'purchase', label: 'خرید' });
  if (can('sales', 'create')) options.push({ value: 'sale', label: 'فروش' });
  if (can('sales_quotes', 'view') && can('sales_quotes', 'create')) {
    options.push({ value: 'quote', label: 'پیش‌فاکتور فروش' });
  }
  return options;
}

export function canBuyServices(can: Can) {
  return can('purchasing', 'create') && can('journals', 'create') && can('journals', 'view')
    && can('chart_of_accounts', 'view');
}

export function invoiceSources(can: Can, returns: boolean): RegisterSource[] {
  const sources: RegisterSource[] = [];
  if (returns && !can('journals', 'view')) return sources;
  if (can('purchasing', 'view')) {
    sources.push({ kind: 'purchase', services: false });
    if (!returns) sources.push({ kind: 'purchase', services: true });
  }
  if (can('sales', 'view') && (!returns || can('inventory', 'view'))) {
    sources.push({ kind: 'sale', services: false });
  }
  return sources;
}

export function tradeSections(can: Can) {
  return [
    { path: 'trade/invoices', label: 'فاکتورها', allowed: invoiceSources(can, false).length > 0 },
    { path: 'sales/quotes', label: 'پیش‌فاکتورها', allowed: can('sales_quotes', 'view') },
    { path: 'trade/returns', label: 'فاکتورهای برگشتی', allowed: invoiceSources(can, true).length > 0 },
    { path: 'sales/commercial/contract', label: 'قراردادها', allowed: can('commercial_contracts', 'view') && can('counterparties', 'view') },
  ].filter(section => section.allowed);
}
