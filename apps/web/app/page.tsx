import { HeartbeatIcon } from '@phosphor-icons/react/dist/ssr';

import { SystemStatusPanel } from '@/components/system/system-status-panel';
import { PageHeader } from '@/components/ui/page-header';
import { AppHeader } from '@/components/workspace/app-header';
import { getSystemStatus } from '@/lib/system-status';

export const dynamic = 'force-dynamic';

export default async function HomePage() {
  const status = await getSystemStatus();
  return (
    <>
      <AppHeader />
      <main className="mx-auto flex max-w-6xl flex-col gap-5 px-5 py-7 md:px-7">
        <PageHeader
          icon={<HeartbeatIcon size={24} weight="duotone" />}
          title="وضعیت سامانه"
          description="آمادگی سرویس‌های نصب این سازمان"
        />
        <SystemStatusPanel status={status} />
      </main>
    </>
  );
}
