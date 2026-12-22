import { apiRequest } from './client';
import type { Journal } from './journals';

export type ReviewPosting = { journal: Journal };
export type CountLineInput = { item_id:string; lot_id:string|null; stock_state:'available'|'quarantined'; counted_quantity:string; reason:string|null };
export type CountInput = { warehouse_id:string; branch_id:string|null; count_date:string; reference:string; lines:CountLineInput[] };
export type Count = Omit<CountInput,'lines'> & { number?:string|null; id:string; version:number; status:string; ledger_based:boolean; lines:(CountLineInput&{position:number;expected_quantity:string;difference_quantity:string})[] };
export type CountVariance = { position:number; difference_quantity:string; valuation_status:string; value_irr:string|null; limitation:string|null; layers:{layer_id:string; quantity:string; value_irr:string}[] };
export type SurplusValuation = { position:number; value_irr:string; evidence:string };
export type ShortagePosting = { count_version:number; version:number; digest:string; status:'draft'|'posted'; journal_id:string; value_irr:string; income_account_id:string|null; surplus_value_irr:string; surpluses:(SurplusValuation&{quantity:string;reason:string|null;inventory_account_id:string})[]; shortages:{position:number; quantity:string; value_irr:string; reason:string|null}[] };
export type ValuationInput = { item_id:string; warehouse_id:string|null; action_kind:'write_down'|'reversal'; as_of:string; amount_irr:string; net_realizable_value_irr:string; evidence:Record<string,string> };
export type Valuation = ValuationInput&{id:string;status:string;version:number;journal_id:string|null};
export type ConsignmentInput = { item_id:string;warehouse_id:string;owner_id:string;quantity:string;reference:string };
export type Consignment = ConsignmentInput&{id:string;status:string};
export type ConsignmentMovement = {number?:string|null;id:string;direction:'in'|'out';quantity:string;value_irr:string;document_date:string;lot_id:string|null};
const root=(id:string)=>`/api/companies/${id}/stage2`;
const list=(id:string,kind:string,offset:number)=>`${root(id)}/${kind}?limit=26&offset=${offset}`;
const posting=(id:string,kind:string,record:string)=>`${root(id)}/${kind}/${record}/posting`;
export const inventoryReviewApi={
  counts:(id:string,offset:number,signal?:AbortSignal)=>apiRequest<Count[]>(list(id,'stocktakes',offset),{signal}),
  createCount:(id:string,body:CountInput,key:string)=>apiRequest<Count>(`${root(id)}/stocktakes`,{method:'POST',body,headers:{'Idempotency-Key':key}}),
  variance:(id:string,record:string,signal?:AbortSignal)=>apiRequest<CountVariance[]>(`${root(id)}/stocktakes/${record}/variances`,{signal}),
  confirm:(id:string,count:Count)=>apiRequest<Count>(`${root(id)}/stocktakes/${count.id}/post`,{method:'POST',body:{version:count.version}}),
  shortage:(id:string,count:string,signal?:AbortSignal)=>apiRequest<ShortagePosting>(posting(id,'stocktakes',count),{signal}),
  prepareShortage:(id:string,count:Count,account:string|null,version:number|null,incomeAccount:string|null=null,surpluses:SurplusValuation[]=[])=>apiRequest<ShortagePosting>(posting(id,'stocktakes',count.id),{method:'PUT',body:{count_version:count.version,journal_version:version,expense_account_id:account,income_account_id:incomeAccount,surpluses}}),
  postShortage:(id:string,count:Count,draft:ShortagePosting)=>apiRequest<ShortagePosting>(`${posting(id,'stocktakes',count.id)}/post`,{method:'POST',body:{count_version:count.version,version:draft.version,digest:draft.digest}}),
  valuations:(id:string,offset:number,signal?:AbortSignal)=>apiRequest<Valuation[]>(list(id,'valuation-actions',offset),{signal}),
  createValuation:(id:string,body:ValuationInput)=>apiRequest<Valuation>(`${root(id)}/valuation-actions`,{method:'POST',body}),
  valuation:(id:string,record:string,signal?:AbortSignal)=>apiRequest<ReviewPosting>(posting(id,'valuation-actions',record),{signal}),
  prepareValuation:(id:string,record:Valuation)=>apiRequest<ReviewPosting>(posting(id,'valuation-actions',record.id),{method:'PUT',body:{version:record.version}}),
  postValuation:(id:string,record:Valuation,journal:Journal)=>apiRequest<ReviewPosting>(`${posting(id,'valuation-actions',record.id)}/post`,{method:'POST',body:{version:journal.version,digest:journal.digest}}),
  consignments:(id:string,offset:number,signal?:AbortSignal)=>apiRequest<Consignment[]>(list(id,'consignments',offset),{signal}),
  createConsignment:(id:string,body:ConsignmentInput)=>apiRequest<Consignment>(`${root(id)}/consignments`,{method:'POST',body}),
  consignmentMovements:(id:string,record:string,signal?:AbortSignal)=>apiRequest<ConsignmentMovement[]>(`${root(id)}/consignments/${record}/movements`,{signal}),
  moveConsignment:(id:string,record:string,body:{direction:'in'|'out';quantity:string;document_date:string;lot_id:string|null},key:string)=>apiRequest<ConsignmentMovement>(`${root(id)}/consignments/${record}/movements`,{method:'POST',body,headers:{'Idempotency-Key':key}}),
};
