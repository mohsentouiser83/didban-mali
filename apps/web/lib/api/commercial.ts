import { apiRequest } from './client';

export type Validity = { valid_from: string; valid_to: string | null };
export type ContractInput = Validity & { counterparty_id: string; contract_kind: string; terms: Record<string, unknown> };
export type PriceInput = Validity & { item_id: string; branch_id?:string|null; sales_channel_id?:string|null; contract_id?:string|null; price_group: string; min_quantity: string; unit_price_irr: string; margin_floor_irr: string | null };
export type CreditInput = Validity & { counterparty_id: string; limit_irr: string };
export type Contract = ContractInput & { id: string; version: number; status: string };
export type PriceRule = PriceInput & { id: string; version: number };
export type CreditLimit = CreditInput & { id: string; version: number };
export type CreditGroupInput = Validity & {credit_group:string;limit_irr:string};
export type CreditGroupLimit = CreditGroupInput & {id:string;version:number};
const root = (id: string) => `/api/companies/${id}/stage2`;
export const commercialApi = {
  creditGroupLimits:(id:string,signal?:AbortSignal)=>apiRequest<CreditGroupLimit[]>(`${root(id)}/credit-group-limits`,{signal}),
  createCreditGroupLimit:(id:string,body:CreditGroupInput)=>apiRequest<CreditGroupLimit>(`${root(id)}/credit-group-limits`,{method:'POST',body}),
  contracts: (id: string, party: string, signal?: AbortSignal) => apiRequest<Contract[]>(`${root(id)}/contracts${party ? `?counterparty_id=${encodeURIComponent(party)}` : ''}`, { signal }),
  prices: (id: string, item: string, signal?: AbortSignal) => apiRequest<PriceRule[]>(`${root(id)}/price-rules${item ? `?item_id=${encodeURIComponent(item)}` : ''}`, { signal }),
  credits: (id: string, party: string, signal?: AbortSignal) => apiRequest<CreditLimit[]>(`${root(id)}/credit-limits${party ? `?counterparty_id=${encodeURIComponent(party)}` : ''}`, { signal }),
  createContract: (id: string, body: ContractInput) => apiRequest<Contract>(`${root(id)}/contracts`, { method: 'POST', body }),
  createPrice: (id: string, body: PriceInput) => apiRequest<PriceRule>(`${root(id)}/price-rules`, { method: 'POST', body }),
  createCredit: (id: string, body: CreditInput) => apiRequest<CreditLimit>(`${root(id)}/credit-limits`, { method: 'POST', body }),
  effectivePrice: (id: string, item: string, group: string, date: string, quantity: string, signal?: AbortSignal, branch?:string, channel?:string, contract?:string) =>
    apiRequest<PriceRule | null>(`${root(id)}/effective-price?${new URLSearchParams({item_id:item,price_group:group,order_date:date,quantity,...(branch?{branch_id:branch}:{}),...(channel?{sales_channel_id:channel}:{}),...(contract?{contract_id:contract}:{})})}`, { signal }),
};
