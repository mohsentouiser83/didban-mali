import type { LinkedCostJournal } from './trade-documents';
import { apiRequest } from './client';
import type { Journal } from './journals';

export type Direction = 'receipt' | 'payment';
export type SettlementInstrumentKind = 'cash_box' | 'bank_account' | 'check' | 'payment_channel';
export type SettlementCheck = {id:string;direction:Direction;counterparty_id:string;branch_id:string|null;reference:string;instrument_date:string;amount_irr:string;status:string};
export type SettlementChannel = {id:string;branch_id:string|null;name:string};
export type Settlement = {
  number?: string | null;
  id: string; direction: Direction; settlement_date: string; counterparty_id: string; counterparty_name: string; purchase_order_id?:string|null; sales_order_id?:string|null;
  bank_fee_irr: string | null;
  branch_id: string | null;
  instrument_kind: SettlementInstrumentKind;
  instrument_id: string;
  settlement_rate_version: number | null;
  settlement_rate_effective_date: string | null;
  settlement_rate_source: string | null;
  instrument_name: string; amount_irr: string; currency_code?:string|null; original_amount?:string|null; settlement_rate_irr?:string|null; reference: string; status: 'unprepared' | 'draft' | 'posted' | 'reversed';
  journal_id: string | null; journal_number: string | null; version: number | null; digest: string | null;
  evidence: string | null; allocated_irr: string | null; advance_irr: string | null; remaining_advance_irr?:string|null; reversal_id: string | null;
  allocations: { invoice_id: string; invoice_reference: string; amount_irr: string; original_amount?:string|null; carrying_rate_irr?:string|null; exchange_difference_irr?:string|null }[];
  entries: { account_code: string; account_title: string; side: 'debit' | 'credit'; amount_irr: string }[];
};
export type SettlementDraft = {
  settlement_date: string; branch_id: string | null; counterparty_id: string; purchase_order_id?:string|null; sales_order_id?:string|null; instrument_kind: SettlementInstrumentKind;
  bank_fee_irr?: string;
  instrument_id: string; amount_irr: string; reference: string; currency_code?:string|null; original_amount?:string|null; settlement_rate_effective_date?:string|null; settlement_rate_version?:number|null; settlement_rate_irr?:string|null; settlement_rate_source?:string|null;
};
export type AdvanceApplication={id:string;invoice_reduction_irr:string|null;invoice_id:string;document_date:string;amount_irr:string;evidence:string;journal:Journal;linked_cost_journals?:LinkedCostJournal[]};
const root = (id: string, direction: Direction) => `/api/companies/${id}/settlements/${direction}`;
const entry = (id: string, direction: Direction, record: string) => `${root(id, direction)}/${record}`;

export const settlementsApi = {
  channels:(id:string,signal?:AbortSignal)=>apiRequest<SettlementChannel[]>(`/api/companies/${id}/treasury/channels`,{signal}),
  async checks(id:string,direction:Direction,signal?:AbortSignal){
    const records: SettlementCheck[] = [];
    for(let offset=0;;offset+=250){
      const page=await apiRequest<SettlementCheck[]>(`/api/companies/${id}/treasury/checks?direction=${direction}&limit=250&offset=${offset}`,{signal});
      records.push(...page);
      if(page.length<250)return records;
    }
  },
  advances:(id:string,direction:Direction,record:string,signal?:AbortSignal)=>apiRequest<AdvanceApplication[]>(`${entry(id,direction,record)}/advance-applications`,{signal}),
  applyAdvance:(id:string,direction:Direction,record:string,body:{invoice_id:string;document_date:string;amount_irr:string;evidence:string},key:string)=>apiRequest<AdvanceApplication>(`${entry(id,direction,record)}/advance-applications`,{method:'POST',body,headers:{'Idempotency-Key':key}}),
  postAdvance:(id:string,direction:Direction,record:string,application:AdvanceApplication)=>apiRequest<AdvanceApplication>(`${entry(id,direction,record)}/advance-applications/${application.id}/post`,{method:'POST',body:{version:application.journal.version,digest:application.journal.digest}}),
  get:(id:string,direction:Direction,record:string,signal?:AbortSignal)=>apiRequest<Settlement>(entry(id,direction,record), { signal }),
  list: (id: string, direction: Direction, signal?: AbortSignal) => apiRequest<Settlement[]>(root(id, direction), { signal }),
  create: (id: string, direction: Direction, body: SettlementDraft, key: string) =>
    apiRequest<Settlement>(root(id,direction), { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  prepare: (id: string, direction: Direction, record: string, body: { version: number | null; evidence: string; allocations: { invoice_id: string; amount_irr: string; original_amount?:string|null }[] }) =>
    apiRequest<Settlement>(`${entry(id,direction,record)}/posting`, { method: 'PUT', body }),
  post: (id: string, direction: Direction, record: string, version: number, digest: string) =>
    apiRequest<Settlement>(`${entry(id,direction,record)}/posting/post`, { method: 'POST', body: { version, digest } }),
  prepareReversal: (id: string, direction: Direction, record: string, body: { document_date: string; reason: string }, key: string) =>
    apiRequest<Journal>(`${entry(id,direction,record)}/reversals`, { method: 'POST', body, headers: { 'Idempotency-Key': key } }),
  postReversal: (id: string, direction: Direction, record: string, journal: Journal) =>
    apiRequest<Journal>(`${entry(id,direction,record)}/reversals/${journal.id}/post`, { method: 'POST', body: { version: journal.version, digest: journal.digest } }),
};
