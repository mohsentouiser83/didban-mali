import { apiRequest } from './client';

export type BudgetScope = {fiscal_year:number;branch_id:string|null;project_id:string|null;cost_center_id:string|null};
export type OverrunPolicy = 'block'|'allow_exception';
export type BudgetRevisionInput = {previous_version:number;limit_irr:string;overrun_policy:OverrunPolicy;evidence:string};
export type BudgetVersion = {budget_id:string;version:number;limit_irr:string;overrun_policy:OverrunPolicy;evidence:string;digest:string;created_by:string;created_at:string;approval:{approved_by:string;approved_at:string}|null};
export type BudgetRegisterEntry = {scope:BudgetScope;versions:BudgetVersion[]};
export type BudgetVariance = BudgetScope & {as_of:string|null;basis:'order_year_net_receipt_cost';original:BudgetVersion|null;approved:BudgetVersion|null;scenario:BudgetVersion|null;receipts_irr:string;returns_irr:string;actual_irr:string;committed_irr:string;original_available_irr:string|null;approved_available_irr:string|null;scenario_available_irr:string|null};
const path=(id:string,scope:BudgetScope,endpoint:string,extra:Record<string,string>={})=>{
  const query=new URLSearchParams(extra);
  for(const field of ['branch_id','project_id','cost_center_id'] as const)if(scope[field])query.set(field,scope[field]);
  return `/api/companies/${id}/budgets/purchases/${scope.fiscal_year}/${endpoint}${query.size?`?${query}`:''}`;
};
export const budgetsApi={
  register:(id:string,year:number,signal?:AbortSignal)=>apiRequest<BudgetRegisterEntry[]>(`/api/companies/${id}/budgets/purchases/${year}/register`,{signal}),
  versions:async(id:string,scope:BudgetScope,signal?:AbortSignal)=>{
    const all:BudgetVersion[]=[];
    for(let before:number|undefined;;){
      const params:Record<string,string>={limit:'100'};
      if(before!==undefined)params.before_version=String(before);
      const rows=await apiRequest<BudgetVersion[]>(path(id,scope,'versions',params),{signal});all.push(...rows);
      if(rows.length<100)return all;
      before=rows[rows.length-1].version;
    }
  },
  revise:(id:string,scope:BudgetScope,body:BudgetRevisionInput)=>apiRequest<BudgetVersion>(path(id,scope,'versions'),{method:'POST',body}),
  approve:(id:string,scope:BudgetScope,version:BudgetVersion)=>apiRequest<BudgetVersion>(path(id,scope,'approve'),{method:'POST',body:{version:version.version,digest:version.digest}}),
  variance:(id:string,scope:BudgetScope,scenario:string,asOf:string,signal?:AbortSignal)=>{
    const query:Record<string,string>={};
    if(asOf)query.as_of=asOf;else if(scenario)query.scenario_version=scenario;
    return apiRequest<BudgetVariance>(path(id,scope,'variance',query),{signal});
  },
};
