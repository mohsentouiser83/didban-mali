'use client';

import { ArrowLeftUpIcon as ArrowUpLeftIcon } from '@solar-icons/react/linear/arrow-left-up';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';

import { Button } from '@/components/ui/button';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { errorMessage } from '@/lib/api/messages';
import { settingsHref, visibleSettingsCategories, type SettingsCategoryId } from '@/lib/settings-catalog';

import { useCompany } from './company-access-provider';
import { settingsCategoryIcons, settingsEntryIcons } from './settings-icons';

export function SettingsCategoryView({ category }: { category: { id: SettingsCategoryId; label: string } }) {
  const { company, can, access, error, loading, reload } = useCompany();
  const authorized = visibleSettingsCategories(can, access).find(item => item.id === category.id);
  const Icon = settingsCategoryIcons[category.id];

  return <>
    <PageHeader title={category.label} icon={<Icon size={24} />} />
    {!access && loading ? <Panel><SkeletonRows rows={5} /></Panel> : !access ? (
      <Panel><ErrorState message={errorMessage(error)} action={<Button variant="secondary" onClick={reload}>تلاش دوباره</Button>} /></Panel>
    ) : !authorized ? (
      <Panel><EmptyState title="دسترسی ندارید" description="برای این دسته تنظیمات مجازی ندارید." /></Panel>
    ) : (
      <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,230px),1fr))] gap-3">
        {authorized.entries.map(entry => {
          const EntryIcon = settingsEntryIcons[entry.id] ?? Icon;
          return <Link key={entry.id} href={settingsHref(company.company_id, entry)}
          className="group flex min-h-36 flex-col gap-3 rounded-panel border border-border bg-surface p-4 text-start motion-safe:transition-colors motion-control hover:border-primary/40 hover:bg-primary-soft focus-visible:border-primary focus-visible:bg-primary-soft active:bg-primary/15">
          <span className="flex items-center justify-between gap-2">
            <span className="grid size-11 shrink-0 place-items-center rounded-control bg-primary text-surface"><EntryIcon size={22} aria-hidden /></span>
            <span className="grid size-8 place-items-center rounded-full bg-primary-soft text-primary motion-safe:transition-colors motion-control group-hover:bg-primary group-hover:text-surface group-focus-visible:bg-primary group-focus-visible:text-surface group-active:bg-primary-hover"><ArrowUpLeftIcon size={16} aria-hidden /></span>
          </span>
          <span className="min-w-0">
            <span className="block text-sm font-medium text-foreground motion-safe:transition-colors motion-control group-hover:text-primary group-focus-visible:text-primary">{entry.label}</span>
            <span className="mt-1 block text-xs leading-relaxed text-muted">{entry.description}</span>
          </span>
        </Link>;
        })}
      </div>
    )}
  </>;
}
