import type { OrderKind } from './api/trade-orders';

type Can = (module: string, action: string) => boolean;
export type InvoiceType = OrderKind | 'quote';
export type RegisterSource = { kind: OrderKind; services: boolean; assetsOnly?: boolean; excludeAssets?: boolean };
export type RegisterMode = 'invoices' | 'returns' | 'returnSources';

export function returnModule(kind: OrderKind) {
  return kind === 'purchase' ? 'purchase_returns' : 'sales_returns';
}

export function canBuyAssets(can: Can, profile: string) {
  return profile === 'commercial' && can('asset_categories', 'view') && can('chart_of_accounts', 'view');
}

export function invoiceTypes(can: Can) {
  const options: { value: OrderKind; label: string }[] = [];
  if (can('purchasing', 'create')) options.push({ value: 'purchase', label: 'خرید کالا' });
  if (can('sales', 'create')) options.push({ value: 'sale', label: 'فروش' });
  return options;
}

export function canBuyServices(can: Can) {
  return can('purchasing', 'create') && can('journals', 'create') && can('journals', 'view')
    && can('chart_of_accounts', 'view');
}

export function invoiceSources(can: Can, mode: RegisterMode): RegisterSource[] {
  const sources: RegisterSource[] = [];
  const creating = mode === 'returnSources';
  const stock = can('inventory', 'view') && (!creating || can('inventory', 'create'));
  const returns = (kind: OrderKind) => mode === 'invoices' || (can('journals', 'view')
    && can(returnModule(kind), 'view') && (!creating || can(returnModule(kind), 'create')));
  if (can('purchasing', 'view') && returns('purchase')) {
    if (!creating || stock) sources.push({ kind: 'purchase', services: false, excludeAssets: mode === 'invoices' });
    if (mode !== 'returns') sources.push({ kind: 'purchase', services: true });
  }
  if (can('sales', 'view') && returns('sale') && (mode === 'invoices' || stock)) {
    sources.push({ kind: 'sale', services: false });
  }
  return sources;
}

export function tradeSections(can: Can) {
  return [
    { path: 'purchases/invoices', label: 'فاکتور خرید', allowed: can('purchasing', 'view') },
    { path: 'sales/invoices', label: 'فاکتور فروش', allowed: can('sales', 'view') },
    { path: 'sales/quotes', label: 'پیش‌فاکتورها', allowed: can('sales_quotes', 'view') },
    { path: 'trade/returns', label: 'فاکتورهای برگشتی', allowed: invoiceSources(can, 'returns').length > 0 },
    { path: 'sales/commercial/contract', label: 'قراردادها', allowed: can('commercial_contracts', 'view') && can('counterparties', 'view') },
  ].filter(section => section.allowed);
}
