import { apiRequest } from './client';
import type { Journal } from './journals';
export type AdjustmentKind = 'refund'|'offset'|'write_off'|'allowance'|'release';
export type AdjustmentInput = {direction:AdjustmentKind;counterparty_id:string;source_invoice_id:string;amount_irr:string;reference:string;original_amount?:string|null};
export type Adjustment = AdjustmentInput & {id:string;status:string;version:number;journal_id:string|null};
export type AdjustmentReview={version:number;document_date:string;evidence:string;source_return_id:string|null;target_invoice_id:string|null;instrument_kind:'cash_box'|'bank_account'|null;instrument_id:string|null;refund_rate_date?:string;refund_rate_version?:number;refund_rate_irr?:string;refund_rate_source?:string};
const root=(id:string)=>`/api/companies/${id}/stage2/settlement-adjustments`;
const posting=(id:string,row:string)=>`${root(id)}/${row}/posting`;
export type PromiseRecord={invoice_id:string;version:number;promised_on:string|null;currency_code:string;promised_amount:string|null;open_at_capture_amount:string|null;recorded_at:string;evidence:string};
const promises=(id:string,invoice:string)=>`/api/companies/${id}/settlements/receipt/open-items/${invoice}/payment-promises`;
export const adjustmentApi={
  list:(id:string,invoice:string,signal?:AbortSignal)=>apiRequest<Adjustment[]>(`${root(id)}?source_invoice_id=${encodeURIComponent(invoice)}&limit=200`,{signal}),
  create:(id:string,body:AdjustmentInput)=>apiRequest<Adjustment>(root(id),{method:'POST',body}),
  review:(id:string,row:string,signal?:AbortSignal)=>apiRequest<{journal:Journal}>(posting(id,row),{signal}),
  prepare:(id:string,row:string,body:AdjustmentReview)=>apiRequest<{journal:Journal}>(posting(id,row),{method:'PUT',body}),
  post:(id:string,row:string,journal:Journal)=>apiRequest<{journal:Journal}>(`${posting(id,row)}/post`,{method:'POST',body:{version:journal.version,digest:journal.digest}}),
  promises:(id:string,invoice:string,signal?:AbortSignal)=>apiRequest<PromiseRecord[]>(promises(id,invoice),{signal}),
  revisePromise:(id:string,invoice:string,body:{expected_version:number;promised_on:string|null;promised_amount:string|null;evidence:string},key:string)=>apiRequest<PromiseRecord>(promises(id,invoice),{method:'POST',body,headers:{'Idempotency-Key':key}}),
};
