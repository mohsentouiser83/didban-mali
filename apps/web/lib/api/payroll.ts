import { apiRequest } from './client';
import type { Journal } from './journals';

export type AgreementInput = { version:number; reference:string; signed_on:string; effective_from:string; effective_through:string|null; job_title:string; workplace:string; wage_basis:'monthly'|'daily'|'hourly'|'piecework'; base_wage_irr:string; fixed_benefits_irr:string|null; wage_day_minutes:number|null; working_terms:string; additional_terms:string|null; evidence:string };
export type Agreement = AgreementInput & { employee_id:string; branch_id:string|null; created_at:string };
export type AttendanceInput = { version:number; regular_minutes:number; overtime_minutes:number; paid_leave_minutes:number; unpaid_leave_minutes:number; evidence:string };
export type Attendance = AttendanceInput & { employee_id:string; work_date:string; agreement_version:number };
export const componentLabels = { base_wage_irr:'حقوق پایه', overtime_irr:'اضافه‌کاری', benefits_irr:'مزایا', bonus_irr:'پاداش', severance_irr:'سنوات', employee_insurance_irr:'بیمه سهم کارمند', employer_insurance_irr:'بیمه سهم کارفرما', payroll_tax_irr:'مالیات حقوق' };
export type Components = Record<keyof typeof componentLabels,string>;
export type Termination = {agreement_version:number;last_work_day:string;evidence:string;provision_irr:string};
export type SlipInput = { version:number|null; components:Components; attendance_evidence:string; rates_evidence:string; payment_due_date:string|null; termination:Termination|null };
export type WorkTotals = {
  agreement_version:number; worked_days:number; paid_days:number; paid_rest_days:number; absence_days:number;
  regular_minutes:number; overtime_minutes:number; paid_leave_minutes:number;
  unpaid_leave_minutes:number; shortage_minutes:number; units:number;
};
export type DailyCoverage = Pick<WorkTotals,'agreement_version'|'absence_days'|'units'> & {
  paid_rest_days:number; unpaid_days:number;
};
export type WorkSegment = {
  agreement_version:number; start_date:string; end_date:string; days:number;
  wage_basis:Agreement['wage_basis']; base_wage_irr:string; fixed_benefits_irr:string|null;
  wage_day_minutes:number|null; recorded_days:number; unclassified_days:number; daily:WorkTotals;
};
export type WorkMethod = 'direct'|'daily';
export type WorkSnapshot = {
  method:WorkMethod; evidence:string; segments:(WorkSegment & WorkTotals)[];
  input:(WorkTotals|DailyCoverage)[];
};
export type MonthlyWork = {
  source:{start_date:string;end_date:string}; source_digest:string; segments:WorkSegment[];
  version:number; saved:WorkSnapshot|null; direct:WorkSnapshot|null; stale:boolean;
  closed:boolean; journal_version:number|null; confirmed:boolean;
};
export type WorkInput = Pick<MonthlyWork,'source_digest'|'version'> & Pick<WorkSnapshot,'method'|'evidence'|'input'>;
export type TaxBand = {upper_irr:string|null;rate_bps:number};
export type PayrollRules = {
  effective_from:string; effective_through:string; evidence:string;
  employee_bps:number; employer_bps:number; overtime_bps:number;
  insurance_excluded_irr:string; insurance_cap_irr:string|null;
  tax_excluded_irr:string; tax_bands:TaxBand[]; bonus_irr:string; payment_due_date:string|null;
};
export type PayrollCalculation = {
  work_version:number; work:WorkSnapshot; rules:PayrollRules; digest:string;
  amounts:Components & {gross_irr:string; net_irr:string};
  bases:{tax:string;insurance:string};
  breakdown:Pick<Components,'base_wage_irr'|'benefits_irr'|'overtime_irr'>[];
};
export type AnnualRules = {
  version:number; minimum_daily_irr:string; annual_leave_days:number; severance_days:number;
  overtime_bps:number; include_fixed_benefits:boolean; evidence:string;
};
export type CalculationKind = 'salary'|'holiday'|'severance'|'leave';
export type CalculationMonth = {
  month:number; start:string; end:string; work_version:number|null; work:WorkSnapshot|null;
  status:'missing'|'stale'|'outside'|'terms'|'rules'|'posted'|'calculated';
  amount_irr:string|null; approved_irr:string|null; journal_version:number|null;
};
export type Entitlement = {
  year:number; month:number|null; kind:CalculationKind; rules:AnnualRules|null;
  rows:CalculationMonth[]; year_days:number; complete:boolean; locked:boolean;
  details: {paid_days:number; daily_wage:string; leave_days:string; exact_irr:string}|Record<string,never>;
  total_irr:string|null; approved_irr:string; balance_irr:string|null;
  digest:string; approved_at:string|null;
};
export type Payslip = { id:string; employee_id:string; fiscal_year:number; fiscal_month:number; journal:Journal; evidence:{ amounts:Components & {gross_irr:string;net_irr:string}; attendance_evidence:string; rates_evidence:string; payment_due_date:string|null; termination?:Termination; calculation?:PayrollCalculation } };
export type PaymentInput = { payment_date:string; instrument_kind:'bank_account'|'cash_box'; instrument_id:string; amount_irr:string; reference:string; evidence:string };
export type Payment = PaymentInput & { id:string; slip_id:string; journal:Journal };
export type DeductionKind = 'insurance'|'tax';
export type DeductionSnapshot = { fiscal_year:number; fiscal_month:number; branch_id:string|null; kind:DeductionKind; start_date:string; end_date:string; pending_slip_ids:string[]; totals:Record<string,string>; rows:({employee_code:string;employee_name:string;journal_id:string;journal_version:number;liability_irr:string}&Record<string,string|number>)[] };
export type DeductionListSummary = { id:string; fiscal_month:number; branch_id:string|null; branch_name:string|null; liability_irr:string; created_at:string; approved_at:string|null };
export type DeductionReview = {digest:string;snapshot:DeductionSnapshot};
export type DeductionList = DeductionReview & {id:string;approved_at:string|null;created_at:string};
const root = (id:string) => `/api/companies/${id}/payroll`;
const employee = (id:string,person:string) => `${root(id)}/employees/${person}`;
const slip = (id:string,person:string,year:number,month:number) => `${employee(id,person)}/payslips/${year}/${month}`;
const monthly = (id:string,person:string,year:number,month:number) => `${employee(id,person)}/monthly-work/${year}/${month}`;
const calculation = (id:string,person:string,year:number,kind:CalculationKind) =>
  `${employee(id,person)}/calculations/${year}/${kind}`;
const monthQuery = (month:number|null) => month ? `?month=${month}` : '';
const deductions = (id:string) => `${root(id)}/deduction-lists`;
const scope = (id:string,year:number,month:number,kind:DeductionKind) => `${deductions(id)}/${year}/${month}/${kind}`;
const branchQuery = (branch:string) => branch ? `?branch_id=${encodeURIComponent(branch)}` : '';
const approval = (journal:Journal) => ({version:journal.version,digest:journal.digest});
export const payrollApi = {
  annualRules:(id:string,year:number,signal?:AbortSignal)=>
    apiRequest<AnnualRules|null>(`${root(id)}/annual-rules/${year}`,{signal}),
  saveAnnualRules:(id:string,year:number,body:AnnualRules)=>
    apiRequest<AnnualRules>(`${root(id)}/annual-rules/${year}`,{method:'PUT',body}),
  calculation:(id:string,person:string,year:number,kind:CalculationKind,month:number|null,signal:AbortSignal)=>
    apiRequest<Entitlement>(calculation(id,person,year,kind)+monthQuery(month),{signal}),
  approveCalculation:(id:string,person:string,review:Entitlement)=>
    apiRequest<Entitlement>(calculation(id,person,review.year,review.kind)+'/approve'+monthQuery(review.month),{
      method:'POST',body:{digest:review.digest},
    }),
  agreements:(id:string,person:string,signal?:AbortSignal)=>apiRequest<Agreement[]>(`${employee(id,person)}/agreements?limit=500`,{signal}),
  saveAgreement:(id:string,person:string,body:AgreementInput)=>apiRequest<Agreement>(`${employee(id,person)}/agreements`,{method:'POST',body}),
  attendance:(id:string,person:string,start:string,end:string,signal?:AbortSignal)=>apiRequest<Attendance[]>(`${employee(id,person)}/attendance?${new URLSearchParams({start_date:start,end_date:end,limit:'500'})}`,{signal}),
  saveAttendance:(id:string,person:string,date:string,body:AttendanceInput)=>apiRequest<Attendance>(`${employee(id,person)}/attendance/${date}`,{method:'PUT',body}),
  monthlyWork:(id:string,person:string,year:number,month:number,signal?:AbortSignal)=>
    apiRequest<MonthlyWork>(monthly(id,person,year,month),{signal}),
  saveMonthlyWork:(id:string,person:string,year:number,month:number,{input,...body}:WorkInput)=>
    apiRequest<MonthlyWork>(monthly(id,person,year,month),{method:'PUT',body:{...body,segments:input}}),
  preview:(id:string,person:string,year:number,month:number,version:number,rules:PayrollRules)=>
    apiRequest<PayrollCalculation>(`${monthly(id,person,year,month)}/preview`,{method:'POST',body:{version,rules}}),
  confirm:(id:string,person:string,year:number,month:number,review:PayrollCalculation)=>
    apiRequest<Payslip>(`${monthly(id,person,year,month)}/confirm`,{
      method:'POST',body:{version:review.work_version,rules:review.rules,digest:review.digest},
    }),
  payslip:(id:string,person:string,year:number,month:number,signal?:AbortSignal)=>apiRequest<Payslip>(slip(id,person,year,month),{signal}),
  prepare:(id:string,person:string,year:number,month:number,body:SlipInput)=>apiRequest<Payslip>(slip(id,person,year,month),{method:'PUT',body}),
  post:(id:string,person:string,year:number,month:number,journal:Journal)=>apiRequest<Payslip>(`${slip(id,person,year,month)}/post`,{method:'POST',body:approval(journal)}),
  payments:async(id:string,person:string,year:number,month:number,signal?:AbortSignal)=>{const all:Payment[]=[];for(let offset=0;;offset+=100){const rows=await apiRequest<Payment[]>(`${slip(id,person,year,month)}/payments?limit=100&offset=${offset}`,{signal});all.push(...rows);if(rows.length<100)return all;}},
  createPayment:(id:string,person:string,year:number,month:number,body:PaymentInput,key:string)=>apiRequest<Payment>(`${slip(id,person,year,month)}/payments`,{method:'POST',body,headers:{'Idempotency-Key':key}}),
  preparePayment:(id:string,person:string,year:number,month:number,payment:Payment)=>apiRequest<Payment>(`${slip(id,person,year,month)}/payments/${payment.id}`,{method:'PUT',body:{version:payment.journal.version}}),
  postPayment:(id:string,person:string,year:number,month:number,payment:Payment)=>apiRequest<Payment>(`${slip(id,person,year,month)}/payments/${payment.id}/post`,{method:'POST',body:approval(payment.journal)}),
  deductionSummaries:(id:string,year:number,kind:DeductionKind,signal?:AbortSignal)=>apiRequest<DeductionListSummary[]>(`${deductions(id)}/${year}/${kind}/summaries`,{signal}),
  deductionPreview:(id:string,year:number,month:number,kind:DeductionKind,branch:string,signal?:AbortSignal)=>apiRequest<DeductionReview>(`${scope(id,year,month,kind)}/preview${branchQuery(branch)}`,{signal}),
  saveDeduction:(id:string,year:number,month:number,kind:DeductionKind,branch:string,digest:string)=>apiRequest<DeductionList>(`${scope(id,year,month,kind)}${branchQuery(branch)}`,{method:'POST',body:{digest}}),
  deduction:(id:string,list:string,signal?:AbortSignal)=>apiRequest<DeductionList>(`${deductions(id)}/${list}`,{signal}),
  approveDeduction:(id:string,list:string,digest:string)=>apiRequest<DeductionList>(`${deductions(id)}/${list}/approve`,{method:'POST',body:{digest}}),
  deductionExport:(id:string,list:string)=>`${deductions(id)}/${list}/accounting-workbook`,
};

export type StaffLoanInput = { kind:'advance'|'loan'; agreed_on:string; principal_irr:string; reference:string; evidence:string; installments:{due_on:string;principal_irr:string}[] };
export type StaffLoan = Omit<StaffLoanInput,'installments'> & {id:string;employee_id:string;branch_id:string|null;disbursed:boolean;outstanding_irr:string;installments:(StaffLoanInput['installments'][number]&{position:number;repaid_irr:string;remaining_irr:string})[];posted_journal_ids:string[]};
export type StaffLoanEventInput = {kind:'disbursement'|'cash_repayment'|'salary_offset';document_date:string;amount_irr:string;evidence:string;installment_position:number|null;instrument_kind:PaymentInput['instrument_kind']|null;instrument_id:string|null;fiscal_year:number|null;fiscal_month:number|null};
export type StaffLoanEvent = StaffLoanEventInput & {journal:Journal;payroll_slip_id:string|null};
export type Remittance = {journal:Journal;year:number;month:number;kind:DeductionKind;amount_irr:string;instrument_id:string;reference:string;evidence:string};
export type RemittanceInput = Omit<PaymentInput,'payment_date'> & {year:number;month:number;kind:DeductionKind;branch_id:string|null;paid_on:string};
const loanRoot=(id:string,person:string)=>`${employee(id,person)}/loans`;
const eventRoot=(id:string,person:string,loan:string)=>`${loanRoot(id,person)}/${loan}/events`;
export const staffLoanApi={
  list:(id:string,person:string,signal?:AbortSignal,offset=0)=>apiRequest<StaffLoan[]>(`${loanRoot(id,person)}?limit=100&offset=${offset}`,{signal}),
  get:(id:string,person:string,loan:string,signal?:AbortSignal)=>apiRequest<StaffLoan>(`${loanRoot(id,person)}/${loan}`,{signal}),
  register:(id:string,person:string,body:StaffLoanInput,key:string)=>apiRequest<StaffLoan>(loanRoot(id,person),{method:'POST',body,headers:{'Idempotency-Key':key}}),
  event:(id:string,person:string,loan:string,journal:string,signal?:AbortSignal)=>apiRequest<StaffLoanEvent>(`${eventRoot(id,person,loan)}/${journal}`,{signal}),
  prepare:(id:string,person:string,loan:string,body:StaffLoanEventInput,key:string)=>apiRequest<StaffLoanEvent>(eventRoot(id,person,loan),{method:'POST',body,headers:{'Idempotency-Key':key}}),
  post:(id:string,person:string,loan:string,journal:Journal)=>apiRequest<StaffLoanEvent>(`${eventRoot(id,person,loan)}/${journal.id}/post`,{method:'POST',body:approval(journal)}),
};
export const remittanceApi={
  create:(id:string,body:RemittanceInput,key:string)=>apiRequest<Remittance>(`${root(id)}/remittances`,{method:'POST',body,headers:{'Idempotency-Key':key}}),
  get:(id:string,journal:string,signal?:AbortSignal)=>apiRequest<Remittance>(`${root(id)}/remittances/${journal}`,{signal}),
};

export async function salaryOffsets(id:string,person:string,slipId:string,signal:AbortSignal){
  let total=0n;
  for(let offset=0;;offset+=100){
    const loans=await staffLoanApi.list(id,person,signal,offset);
    const events=await Promise.all(loans.flatMap(loan=>loan.posted_journal_ids.map(journal=>staffLoanApi.event(id,person,loan.id,journal,signal))));
    for(const event of events)if(event.kind==='salary_offset'&&event.payroll_slip_id===slipId&&event.journal.status==='posted')total+=BigInt(event.amount_irr);
    if(loans.length<100)return total;
  }
}
