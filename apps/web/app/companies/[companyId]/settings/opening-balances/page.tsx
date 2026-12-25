import { redirect } from 'next/navigation';

export default async function Page({ params }: PageProps<'/companies/[companyId]/settings/opening-balances'>) {
  const { companyId } = await params;
  redirect(`/companies/${encodeURIComponent(companyId)}/journals/open-close`);
}
