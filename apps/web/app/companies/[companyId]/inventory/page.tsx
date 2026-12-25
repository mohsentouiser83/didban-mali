import { redirect } from 'next/navigation';

export default async function Page({ params, searchParams }: {
  params: Promise<{ companyId: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { companyId } = await params;
  const { view, ...filters } = await searchParams;
  const base = `/companies/${companyId}/inventory`;
  if (view === 'cardex') {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) {
      if (typeof value === 'string') query.set(key, value);
    }
    redirect(`${base}/cardex?${query}`);
  }
  redirect(`${base}/receipts`);
}
