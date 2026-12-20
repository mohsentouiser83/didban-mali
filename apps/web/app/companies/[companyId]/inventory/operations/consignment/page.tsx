import { redirect } from 'next/navigation';

export default async function Page({params}: {params: Promise<{companyId: string}>}) {
  const {companyId} = await params;
  redirect(`/companies/${companyId}/inventory/receipts?type=consignment_receipt`);
}
