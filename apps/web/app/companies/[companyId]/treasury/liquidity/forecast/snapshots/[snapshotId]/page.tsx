import { ForecastActualsView } from '@/components/treasury/forecast-actuals-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default async function Page({params,searchParams}:{params:Promise<{snapshotId:string}>;searchParams:Promise<{as_of?:string}>}){
  const [{snapshotId},{as_of}]=await Promise.all([params,searchParams]);
  return <RequirePermission module="treasury" action="view"><ForecastActualsView snapshot={snapshotId} cutoff={typeof as_of==='string'?as_of:''}/></RequirePermission>;
}
