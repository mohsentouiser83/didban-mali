import { apiRequest } from './client';

export const masterDataKind = {
  counterparty: { label: 'طرف حساب', plural: 'طرف‌های حساب', module: 'counterparties', description: 'تعریف مشتریان، تأمین‌کنندگان و کارمندان' },
  item: { label: 'کالا یا خدمت', plural: 'کالاها و خدمات', module: 'items', description: 'تعریف کالا، خدمات و واحد اندازه‌گیری' },
  warehouse: { label: 'انبار', plural: 'انبار‌ها', module: 'warehouses', description: 'تعریف انبار‌های اصلی و فرعی و شعبهٔ هر انبار' },
  bank_account: { label: 'حساب بانکی', plural: 'حساب‌های بانکی', module: 'bank_accounts', description: 'تعریف حساب‌های بانکی، ارز و شعبهٔ مرتبط' },
  cash_box: { label: 'صندوق', plural: 'صندوق‌ها', module: 'cashboxes', description: 'تعریف صندوق‌های نقدی، ارز و شعبهٔ مرتبط' },
  employee: { label: 'کارمند', plural: 'کارمندان', module: 'payroll', description: 'تعریف کارکنان شرکت' },
  project: { label: 'پروژه', plural: 'پروژه‌ها', module: 'dimensions', description: 'تعریف پروژه‌ها برای تفکیک درآمد و هزینه' },
  cost_center: { label: 'مرکز هزینه', plural: 'مراکز هزینه', module: 'dimensions', description: 'تعریف مراکز هزینه برای تفکیک و تحلیل هزینه‌ها' },
  sales_channel: { label: 'کانال فروش', plural: 'کانال‌های فروش', module: 'dimensions', description: 'تعریف کانال‌ها برای تفکیک و تحلیل فروش' },
} as const;

export type MasterKind = keyof typeof masterDataKind;
export const bankAccountTypes = {
  current: 'جاری',
  savings: 'پس‌انداز',
  deposit: 'سپرده',
  other: 'سایر',
} as const;
export type BankAccountType = keyof typeof bankAccountTypes;
export const counterpartyRoles = {
  customer: 'مشتری',
  supplier: 'تأمین‌کننده',
  both: 'مشتری و تأمین‌کننده',
  employee: 'کارمند',
} as const;
export type CounterpartyRole = keyof typeof counterpartyRoles;
export type MasterRecord = {
  counterparty_role?: CounterpartyRole | null;
  id: string;
  kind: MasterKind;
  code: string;
  name: string;
  is_active: boolean;
  is_service: boolean;
  version: number;
  branch_id: string | null;
  parent_warehouse_id?: string | null;
  currency_code: string | null;
  bank_account_number?: string | null;
  bank_iban?: string | null;
  bank_account_type?: BankAccountType | null;
  unit: string | null;
  secondary_unit?: string | null;
  tax_item_id?: string | null;
  vat_percent?: string | null;
};

export type MeasurementUnit = {
  id: string;
  name: string;
  parent_id: string | null;
  base_quantity: string | null;
};

export function warehouseLabel(warehouses: MasterRecord[], warehouseId: string): string {
  const warehouse=warehouses.find(row=>row.id===warehouseId);
  if(!warehouse)return warehouseId;
  const parent=warehouses.find(row=>row.id===warehouse.parent_warehouse_id);
  return parent?`${parent.name} / ${warehouse.name}`:warehouse.name;
}

export type MasterInput = Pick<MasterRecord, 'code' | 'name' | 'branch_id' | 'parent_warehouse_id' |
  'currency_code' | 'unit' | 'secondary_unit' | 'tax_item_id' | 'vat_percent'> & {
  bank_details?: { account_number: string | null; iban: string | null; account_type: BankAccountType | null };
  commercial_profile?: CounterpartyCommercialProfile;
};
export type UnitConversion={unit:string;base_quantity:string};
export type ItemBarcode={barcode:string;unit:string|null};
export type CounterpartyCommercialDetails = {
  contacts: { name: string; phone: string; email: string }[];
  addresses: { label: string; address: string; postal_code: string | null }[];
};
export type CounterpartyCommercialProfile = {
  version: number;
  role: CounterpartyRole;
  details: CounterpartyCommercialDetails;
};
export type InventoryProfile={item_id:string;version:number;base_unit:string;quantity_scale:number;valuation_method:string;tracks_lots:boolean;tracks_serials:boolean;valuation_start_date:string;weight_per_base_unit:string|null};
export type Currency = {
  code: string;
  name: string;
  default_rate_source: string | null;
  version: number;
};

const root = (id: string) => `/api/companies/${encodeURIComponent(id)}/master-data`;

export type ReferenceKind = 'item' | 'service' | 'counterparty';
export type ReferenceOption = Pick<MasterRecord, 'id' | 'name' | 'code' | 'unit'>;

export const masterApi = {
  units: (id: string, signal?: AbortSignal) =>
    apiRequest<MeasurementUnit[]>(`${root(id)}/units`, { signal }),
  createUnit: (id: string, name: string, parent_id: string | null, base_quantity: string | null) =>
    apiRequest<MeasurementUnit>(`${root(id)}/units`, { method: 'POST', body: { name, parent_id, base_quantity } }),
  setUnitFactor: (id: string, unitId: string, base_quantity: string) =>
    apiRequest<MeasurementUnit>(`${root(id)}/units/${unitId}/factor`, { method: 'PUT', body: { base_quantity } }),
  options(id: string, kind: ReferenceKind, signal: AbortSignal | undefined, search = '', offset = 0, recordId?: string) {
    const query = new URLSearchParams({ search, offset: String(offset) });
    if (recordId) query.set('record_id', recordId);
    return apiRequest<ReferenceOption[]>(`${root(id)}/options/${kind}?${query}`, { signal });
  },
  list(id: string, kind: MasterKind, signal?: AbortSignal, branchId?: string) {
    const filter = branchId ? `?branch_id=${encodeURIComponent(branchId)}` : '';
    return apiRequest<MasterRecord[]>(`${root(id)}/${kind}${filter}`, { signal });
  },
  async stockItems(id: string, signal?: AbortSignal): Promise<MasterRecord[]> {
    const records = await apiRequest<MasterRecord[]>(`${root(id)}/item`, { signal });
    return records.filter(record => !record.is_service);
  },
  create: (id: string, kind: MasterKind, body: MasterInput & {tracks_lots?:boolean;tracks_serials?:boolean;is_service?:boolean}) =>
    apiRequest<MasterRecord>(`${root(id)}/${kind}`, { method: 'POST', body }),
  update: (id: string, record: MasterRecord, body: MasterInput) =>
    apiRequest<MasterRecord>(`${root(id)}/${record.kind}/${record.id}`, {
      method: 'PUT', body: { ...body, version: record.version },
    }),
  activate: (id: string, record: MasterRecord) =>
    apiRequest<MasterRecord>(`${root(id)}/${record.kind}/${record.id}/activation`, {
      method: 'PUT', body: { is_active: !record.is_active, version: record.version },
    }),
  counterpartyProfile:(id:string,party:string,signal?:AbortSignal)=>apiRequest<CounterpartyCommercialProfile>(`${root(id)}/counterparty/${party}/commercial-profile`,{signal}),
  lookupBarcode:(id:string,barcode:string,signal?:AbortSignal)=>apiRequest<ItemBarcode&{item_id:string}>(`${root(id)}/item-barcode-lookup?${new URLSearchParams({barcode})}`,{signal}),
  itemUnits:(id:string,item:string,signal?:AbortSignal)=>apiRequest<UnitConversion[]>(`${root(id)}/item/${item}/units`,{signal}),
  inventoryProfile:(id:string,item:string,signal?:AbortSignal)=>apiRequest<InventoryProfile>(`${root(id)}/item/${item}/inventory-profile`,{signal}),
  currencies: (id: string, signal?: AbortSignal) =>
    apiRequest<Currency[]>(`${root(id)}/currencies`, { signal }),
  setCurrency: (id: string, code: string, body: Omit<Currency, 'code'>) =>
    apiRequest<Currency>(`${root(id)}/currencies/${encodeURIComponent(code)}`, { method: 'PUT', body }),
};
