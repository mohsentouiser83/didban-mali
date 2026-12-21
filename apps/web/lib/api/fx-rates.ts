import { apiRequest } from './client';

export type FxRate={currency_code:string;effective_date:string;version:number;rate_irr:string;source:string;source_evidence:string;is_manual?:boolean;reason?:string|null};
export type FxRateProposal={currency_code:string;target_date:string;proposed_effective_date:string|null;proposed_version:number|null;proposed_rate_irr:string|null;proposed_source:string|null;needs_confirmation:boolean};
type Confirmation={target_date:string;source:string;evidence:string;reason:string;rate_effective_date?:string;rate_version?:number;rate_irr?:string};
const root=(id:string,currency:string)=>`/api/companies/${id}/fx-rates/${encodeURIComponent(currency)}`;
export const fxRatesApi={
  listAll:(id:string,signal?:AbortSignal)=>apiRequest<FxRate[]>(`/api/companies/${id}/fx-rates`,{signal}),
  create:(id:string,currency:string,body:{effective_date:string;rate_irr:string;source:string;source_evidence:string;reason?:string|null})=>apiRequest<FxRate>(root(id,currency),{method:'POST',body}),
  list:(id:string,currency:string,signal?:AbortSignal)=>apiRequest<FxRate[]>(root(id,currency),{signal}),
  proposal:(id:string,currency:string,date:string,signal?:AbortSignal)=>apiRequest<FxRateProposal>(`${root(id,currency)}/proposal?${new URLSearchParams({target_date:date})}`,{signal}),
  confirm:(id:string,currency:string,body:Confirmation)=>apiRequest<FxRate>(`${root(id,currency)}/confirm`,{method:'POST',body}),
};

export type RevaluationKind = 'invoices' | 'instruments';
export type InvoiceRevaluation = {
  invoice_id: string; invoice_journal_id: string; direction: 'receipt' | 'payment'; currency_code: string;
  rate_irr: string; rate_version: number; rate_source: string; original_open: string; before_irr: string; after_irr: string;
  delta_irr: string; opening_position?: number; customer_credit?: boolean; supplier_credit?: boolean;
};
export type InstrumentRevaluation = {
  instrument_id: string; currency_code: string; leg: {account_id:string;detail1_id:string|null;detail2_id:string|null};
  original_balance: string; before_irr: string; after_irr: string; rate_irr: string; rate_version: number; rate_source: string;
};
type RevaluationPreview = { as_of: string; branch_id: string|null; digest: string; limitations: string[]; lines?: InvoiceRevaluation[]; closing_positions?: InvoiceRevaluation[]; positions?: InstrumentRevaluation[] };
type RevaluationDraft = { journal: import('./journals').Journal; basis_digest: string; invoices?: InvoiceRevaluation[]; positions?: InstrumentRevaluation[] };
const revaluationRoot = (id:string,kind:RevaluationKind) => `/api/companies/${id}/fx-rates/revaluation/${kind}`;
export const revaluationApi = {
  preview(id:string,kind:RevaluationKind,date:string,branch:string,signal?:AbortSignal) {
    const query=new URLSearchParams({as_of:date}); if(branch)query.set('branch_id',branch);
    return apiRequest<RevaluationPreview>(`${revaluationRoot(id,kind)}?${query}`,{signal});
  },
  prepare:(id:string,kind:RevaluationKind,body:{as_of:string;branch_id:string|null;digest:string})=>
    apiRequest<RevaluationDraft>(revaluationRoot(id,kind),{method:'POST',body}),
};
