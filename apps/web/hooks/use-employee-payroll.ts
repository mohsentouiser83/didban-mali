'use client';

import { useResource } from '@/hooks/use-resource';
import { useCompany } from '@/components/workspace/company-access-provider';
import { usePayrollPeriod } from '@/components/payroll/payroll-shared';
import { isApiError } from '@/lib/api/client';
import { payrollApi } from '@/lib/api/payroll';

export function useEmployeePayroll(person:string,enabled:boolean){
  const {company:{company_id:id},can}=useCompany();
  const period=usePayrollPeriod();
  const {numericYear:year,month}=period;
  const key=enabled&&period.valid?`${id}:${person}:${year}:${month}`:null;
  const canWork=can('attendance','view')&&can('employment_agreements','view');
  const canReadSlip=can('payslips','view')&&can('journals','view');
  const work=useResource(key&&canWork?`monthly-work:${key}`:null,
    signal=>payrollApi.monthlyWork(id,person,year,month,signal));
  const slip=useResource(key&&canReadSlip?`payroll-slip:${key}`:null,async signal=>{
    try{return await payrollApi.payslip(id,person,year,month,signal);}
    catch(error){if(isApiError(error)&&error.status===404)return null;throw error;}
  });
  return {period,work,slip,canWork,canReadSlip};
}
