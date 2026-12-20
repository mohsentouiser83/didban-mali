import { apiRequest } from './client';
import type { OrderKind } from './trade-orders';

export type VatTreatment = 'taxable'|'exempt'|'zero_rated';
export type VatRuleInput = {previous_version:number;effective_from:string;effective_through:string;treatment:VatTreatment;rate_percent:string;source_authority:string;source_reference:string;source_issued_on:string;scope_evidence:string};
export type VatRule = Omit<VatRuleInput,'previous_version'> & {id:string;item_id:string;direction:OrderKind;version:number;digest:string;created_at:string;approval:{approved_by:string;approved_at:string}|null};
export type VatPreview = {invoice_id:string;document_date:string;branch_id:string|null;basis:'invoice_prices'|'prepared_invoice_lines'|'posted_invoice_lines';journal_id:string|null;journal_version:number|null;journal_digest:string|null;basis_irr:string;calculated_vat_irr:string|null;covered_vat_irr:string;fractional_rial:boolean;lines:{line_id:string;item_id:string;basis_irr:string;rule_id:string|null;rule_version:number|null;treatment:VatTreatment|null;rate_percent:string|null;calculated_vat_irr:string|null}[]};
export type VatReconciliation = {through_date:string;branch_id:string|null;status:'matched'|'differences'|'no_activity'|'incomplete';controls:{role:'input_vat'|'output_vat';account_ids:string[];source_irr:string;ledger_irr:string;difference_irr:string}[]};
export type FiscalSubject = 'original'|'correction'|'cancellation'|'return';
export type ObservationStatus = 'accepted'|'rejected'|'pending'|'unknown';
export type ComparisonStatus = 'unlinked'|'differences'|'matched_available_fields';
export type Observation = {report_version:string;document_date:string;company_economic_code:string|null;counterparty_economic_code:string|null;net_irr:string;vat_irr:string;other_levies_irr:string;gross_irr:string;observed_status:ObservationStatus;status_reference:string|null;reason:string|null};
export type InvoiceLink = {order_id:string;invoice_id:string;journal_version:number;journal_digest:string};
export type FiscalComparisonInput = {direction:OrderKind;branch_id:string|null;fiscal_id:string;subject:FiscalSubject;reference_fiscal_id:string|null;source_sha256:string;source_row:number;observation:Observation;invoice:InvoiceLink|null};
export type FiscalComparison = Omit<FiscalComparisonInput,'observation'|'invoice'> & {id:string;version:number;supersedes_id:string|null;observed:Observation;invoice_id:string|null;journal_id:string|null;journal_version:number|null;snapshot:{comparison_status:ComparisonStatus;reference_found:boolean|null;differences:string[];coverage_gaps:string[];local:Record<string,string|null>|null;order_id:string|null;invoice_reference:string|null;journal_digest:string|null;journal_number:string|null;journal_positions:number[]|null;company_settings_version:number|null};created_at:string};
export type UnmatchedInvoice = InvoiceLink & {branch_id:string|null;document_date:string;invoice_reference:string;journal_id:string;recorded_gross_irr:string};
const root=(id:string)=>`/api/companies/${id}/tax`;
const rules=(id:string,item:string,direction:OrderKind)=>`${root(id)}/vat/items/${item}/${direction}/rules`;
const fiscal=(id:string)=>`${root(id)}/fiscal-comparisons`;
async function all<T>(path:string,query:URLSearchParams,signal?:AbortSignal):Promise<T[]> {
  const values:T[]=[];
  for(let offset=0;;offset+=100){query.set('offset',String(offset));query.set('limit','100');const rows=await apiRequest<T[]>(`${path}?${query}`,{signal});values.push(...rows);if(rows.length<100)return values;}
}
export const taxApi={
  allRules:(id:string,signal?:AbortSignal)=>all<VatRule>(`${root(id)}/vat/rules`,new URLSearchParams(),signal),
  rules:(id:string,item:string,direction:OrderKind,signal?:AbortSignal)=>all<VatRule>(rules(id,item,direction),new URLSearchParams(),signal),
  reviseRule:(id:string,item:string,direction:OrderKind,body:VatRuleInput)=>apiRequest<VatRule>(rules(id,item,direction),{method:'POST',body}),
  approveRule:(id:string,rule:VatRule)=>apiRequest<VatRule>(`${root(id)}/vat/rules/${rule.id}/approve`,{method:'POST',body:{digest:rule.digest}}),
  preview:(id:string,direction:OrderKind,order:string,invoice:string,signal?:AbortSignal)=>apiRequest<VatPreview>(`${root(id)}/vat/invoices/${direction}/${order}/${invoice}/preview`,{signal}),
  reconcile:(id:string,date:string,branch:string,signal?:AbortSignal)=>{const query=new URLSearchParams({through_date:date});if(branch)query.set('branch_id',branch);return apiRequest<VatReconciliation>(`${root(id)}/vat/reconciliation?${query}`,{signal});},
  comparisons:(id:string,direction:OrderKind,status:ComparisonStatus|'',fiscalId:string,offset:number,signal?:AbortSignal)=>{const query=new URLSearchParams({direction,limit:'50',offset:String(offset)});if(status)query.set('comparison_status',status);if(fiscalId)query.set('fiscal_id',fiscalId);return apiRequest<FiscalComparison[]>(`${fiscal(id)}?${query}`,{signal});},
  comparison:(id:string,record:string,signal?:AbortSignal)=>apiRequest<FiscalComparison>(`${fiscal(id)}/${record}`,{signal}),
  compare:(id:string,body:FiscalComparisonInput)=>apiRequest<FiscalComparison>(fiscal(id),{method:'POST',body}),
  link:(id:string,record:string,body:InvoiceLink)=>apiRequest<FiscalComparison>(`${fiscal(id)}/${record}/link-invoice`,{method:'POST',body}),
  unmatched:(id:string,direction:OrderKind,year:number,branch:string,offset:number,signal?:AbortSignal)=>{const query=new URLSearchParams({direction,fiscal_year:String(year),limit:'50',offset:String(offset)});if(branch)query.set('branch_id',branch);return apiRequest<UnmatchedInvoice[]>(`${root(id)}/fiscal-unmatched-invoices?${query}`,{signal});},
};
