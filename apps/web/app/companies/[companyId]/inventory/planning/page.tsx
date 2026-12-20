import { redirect } from 'next/navigation';

export default async function Page({params,searchParams}: {params: Promise<{companyId:string}> ; searchParams: Promise<Record<string,string|string[]|undefined>>}) {
  const {companyId}=await params;
  const query=new URLSearchParams();
  for(const [key,value] of Object.entries(await searchParams)) {
    if(Array.isArray(value))value.forEach(entry=>query.append(key,entry));
    else if(value!==undefined)query.set(key,value);
  }
  query.set('view','planning');
  redirect(`/companies/${companyId}/inventory?${query}`);
}
