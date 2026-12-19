import { apiRequest } from './client';
import type { Journal } from './journals';
export type CommissionTerm = {contract_version:number;payee_id:string;liability_account_id:string;rate_percent:string;evidence:string};
export type CommissionPreview={invoice_id:string;contract_id:string;contract_version:number;payee_id:string;as_of:string;rate_percent:string;net_irr:string;accrued_irr:string;change_irr:string;terms_evidence:string;digest:string;prior_journals:string[]};
const root=(id:string,order:string,invoice:string)=>`/api/companies/${id}/trade/sale/orders/${order}/documents/invoice/${invoice}/commission`;
export const commissionApi={
  setTerm:(id:string,contract:string,body:CommissionTerm)=>apiRequest<CommissionTerm>(`/api/companies/${id}/stage2/contracts/${contract}/commission-terms`,{method:'PUT',body}),
  preview:(id:string,order:string,invoice:string,date:string,signal?:AbortSignal)=>apiRequest<CommissionPreview>(`${root(id,order,invoice)}?as_of=${encodeURIComponent(date)}`,{signal}),
  prepare:(id:string,order:string,invoice:string,review:CommissionPreview)=>apiRequest<Journal>(root(id,order,invoice),{method:'POST',body:{as_of:review.as_of,digest:review.digest}}),
  post:(id:string,order:string,invoice:string,journal:Journal)=>apiRequest<Journal>(`${root(id,order,invoice)}/${journal.id}/post`,{method:'POST',body:{version:journal.version,digest:journal.digest}}),
};
