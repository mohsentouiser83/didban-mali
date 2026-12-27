import { apiRequest } from './client';
import type { Journal } from './journals';

export type DepreciationMethod = 'straight_line' | 'declining_balance' | 'double_declining' | 'sum_of_years' | 'units_of_production';
export type Production = {version:number;units:string;evidence:string};
export type CategoryInput = { life_days:number|null;depreciation_method:DepreciationMethod|null; code:string;name:string;cost_account_id:string;accumulated_account_id:string|null;expense_account_id:string|null };
export type AssetCategory = CategoryInput & {id:string};
export type AssetInput = {code:string;name:string;category_id:string;parent_asset_id:string|null;serial_number:string|null;location:string;custodian:string|null;acquired_on:string;basis:'acquired'|'opening';source_journal_id:string;cost_position:number;cost_irr:string;accumulated_position:number|null;opening_accumulated_irr:string;evidence:string};
export type Asset = AssetInput & {id:string;branch_id:string|null;source_version:number;recognized_on:string;
  purchase_line_id: string | null; purchase_unit: number | null };
export type PurchaseUnit = {
  unit_number: number;
  code: string;
  name: string;
  location: string;
  custodian: string | null;
  serial_number: string | null;
  cost_irr: string;
};
export type PurchaseBatch = {
  source_journal_id: string;
  source_version: number;
  digest: string;
  category_name: string;
  total_irr: string;
  units: (PurchaseUnit & { asset_id: string | null })[];
};
export type PurchaseSource = { companyId: string; orderId: string; invoiceId: string; lineId: string };
const purchasePath = (source: PurchaseSource) =>
  `${root(source.companyId)}/purchases/${source.orderId}/${source.invoiceId}/lines/${source.lineId}`;
export type CommissionInput = {in_service_on:string;method:DepreciationMethod|'nondepreciable';expected_units:string|null;life_days:number|null;residual_irr:string;evidence:string};
export type Commission = CommissionInput & {id:string};
export type Custody = {version:number;moved_on:string;location:string;custodian:string|null;evidence:string|null};
export type AssetPosition = {asset:Asset;as_of:string|null;commissioning:Commission|null;custody:Custody;retired_on:string|null;accumulated_irr:string;impairment_irr:string;carrying_irr:string;
  purchase: { order_id: string; invoice_id: string; line_id: string } | null };
export type DepreciationQuote = {expected_units:string|null;period_units:string|null;production_version:number|null;production_evidence:string|null;asset_id:string;fiscal_year:number;month:number;period_start:string;period_end:string;in_service_on:string;basis_start:string;method:string;useful_days:number|null;cost_irr:string;residual_irr:string;opening_accumulated_irr:string;prior_accumulated_irr:string;depreciation_irr:string;ending_accumulated_irr:string;ending_carrying_irr:string;earlier_charge_in_period_irr:string;impairment_irr:string};
export type Depreciation = {depreciation_id:string;quote:DepreciationQuote;journal:Journal};
export type RetirementInput = {version:number|null;retired_on:string;reason:string;evidence:string;proceeds_irr:string;instrument_kind:'bank_account'|'cash_box'|null;instrument_id:string|null};
export type Retirement = Omit<RetirementInput,'version'> & {retirement_id:string;gain_irr:string;loss_irr:string;journal:Journal};
export type ImpairmentInput = {effective_on:string;recoverable_irr:string;residual_irr:string;contra_account_id:string;result_account_id:string;evidence:string;reason:string};
export type Impairment = ImpairmentInput & {asset_id:string;carrying_before_irr:string;carrying_irr:string;change_irr:string;impairment_irr:string;current_depreciation_irr:string;journal:Journal};
export type AssetScope = 'all' | 'opening' | 'depreciation';
export type AssetSale = {
  asset_id: string;
  branch_id: string | null;
  code: string;
  name: string;
  retired_on: string | null;
  proceeds_irr: string | null;
  status: 'draft' | 'posted' | null;
};
const root=(id:string)=>`/api/companies/${id}/fixed-assets`;
const asset=(id:string,record:string)=>`${root(id)}/${record}`;
const period=(id:string,record:string,year:number,month:number)=>`${asset(id,record)}/depreciation/${year}/${month}`;
type Approval = Pick<Journal, 'id' | 'version' | 'digest'>;
const approval=(journal:Approval)=>({version:journal.version,digest:journal.digest});
async function all<T>(path:string,signal?:AbortSignal,filters?:URLSearchParams):Promise<T[]> {
  const result:T[]=[];
  for(let offset=0;;offset+=100){const rows=await apiRequest<T[]>(`${path}?limit=100&offset=${offset}${filters ? '&' + filters : ''}`,{signal});result.push(...rows);if(rows.length<100)return result;}
}
export const fixedAssetsApi={
  purchaseUnits: (source: PurchaseSource, signal: AbortSignal) =>
    apiRequest<PurchaseBatch>(purchasePath(source), { signal }),
  completePurchase: (source: PurchaseSource, batch: PurchaseBatch, units: PurchaseUnit[]) =>
    apiRequest<PurchaseBatch>(purchasePath(source), {
      method: 'POST',
      body: { source_journal_id: batch.source_journal_id, source_version: batch.source_version, digest: batch.digest, units },
    }),
  categories:(id:string,signal?:AbortSignal)=>all<AssetCategory>(`${root(id)}/categories`,signal),
  createCategory:(id:string,body:CategoryInput)=>apiRequest<AssetCategory>(`${root(id)}/categories`,{method:'POST',body}),
  list: (id: string, signal?: AbortSignal, scope: AssetScope = 'all') =>
    all<Asset>(root(id), signal, new URLSearchParams({ scope })),
  sales: (id: string, signal: AbortSignal, available = false) =>
    all<AssetSale>(`${root(id)}/sales`, signal, new URLSearchParams({ available: String(available) })),
  register:(id:string,body:AssetInput)=>apiRequest<Asset>(root(id),{method:'POST',body}),
  position:(id:string,record:string,signal?:AbortSignal,asOf?:string)=>apiRequest<AssetPosition>(`${asset(id,record)}${asOf?`?as_of=${asOf}`:''}`,{signal}),
  commission:(id:string,record:string,body:CommissionInput)=>apiRequest<Commission>(`${asset(id,record)}/commission`,{method:'POST',body}),
  custody:(id:string,record:string,signal?:AbortSignal)=>all<Custody>(`${asset(id,record)}/custody`,signal),
  move:(id:string,record:string,body:Custody)=>apiRequest<Custody>(`${asset(id,record)}/custody`,{method:'POST',body}),
  production:(id:string,record:string,year:number,month:number,signal?:AbortSignal)=>apiRequest<Production|null>(`${period(id,record,year,month)}/production`,{signal}),
  saveProduction:(id:string,record:string,year:number,month:number,body:Production)=>apiRequest<Production>(`${period(id,record,year,month)}/production`,{method:'PUT',body}),
  preview:(id:string,record:string,year:number,month:number,signal?:AbortSignal)=>apiRequest<DepreciationQuote>(`${period(id,record,year,month)}/preview`,{signal}),
  depreciation:(id:string,record:string,year:number,month:number,signal?:AbortSignal)=>apiRequest<Depreciation>(period(id,record,year,month),{signal}),
  prepareDepreciation:(id:string,record:string,year:number,month:number,version:number|null)=>apiRequest<Depreciation>(period(id,record,year,month),{method:'PUT',body:{version}}),
  postDepreciation:(id:string,record:string,year:number,month:number,journal:Approval)=>apiRequest<Depreciation>(`${period(id,record,year,month)}/post`,{method:'POST',body:approval(journal)}),
  retirement:(id:string,record:string,signal?:AbortSignal)=>apiRequest<Retirement>(`${asset(id,record)}/retirement`,{signal}),
  prepareRetirement:(id:string,record:string,body:RetirementInput)=>apiRequest<Retirement>(`${asset(id,record)}/retirement`,{method:'PUT',body}),
  postRetirement:(id:string,record:string,journal:Approval)=>apiRequest<Retirement>(`${asset(id,record)}/retirement/post`,{method:'POST',body:approval(journal)}),
  impairments:(id:string,record:string,signal?:AbortSignal)=>all<Impairment>(`${asset(id,record)}/impairments`,signal),
  prepareImpairment:(id:string,record:string,body:ImpairmentInput,key:string)=>apiRequest<Impairment>(`${asset(id,record)}/impairments`,{method:'POST',body,headers:{'Idempotency-Key':key}}),
  impairment:(id:string,record:string,journal:string,signal?:AbortSignal)=>apiRequest<Impairment>(`${asset(id,record)}/impairments/${journal}`,{signal}),
  postImpairment:(id:string,record:string,journal:Approval)=>apiRequest<Impairment>(`${asset(id,record)}/impairments/${journal.id}/post`,{method:'POST',body:approval(journal)}),
};
