import { redirect } from 'next/navigation';

import { findSettingsEntry, settingsHref } from '@/lib/settings-catalog';

export default async function Page({ params }: { params: Promise<{ companyId: string }> }) {
  const { companyId } = await params;
  redirect(settingsHref(companyId, findSettingsEntry('asset-categories')));
}
