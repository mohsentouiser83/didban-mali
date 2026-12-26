'use client';

import { ArrowRightIcon } from '@solar-icons/react/linear/arrow-right';
import { SettingsIcon as GearSixIcon } from '@solar-icons/react/bold-duotone/settings';
import { PanelRightIcon as SidebarSimpleIcon } from '@solar-icons/react/linear/panel-right';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { usePathname, useSearchParams } from 'next/navigation';
import { useState, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { cn } from '@/lib/cn';
import { activeSettingsCategory, settingsCategoryHref, visibleSettingsCategories } from '@/lib/settings-catalog';

import { useCompany } from './company-access-provider';
import { settingsCategoryIcons } from './settings-icons';
import { WorkspaceMain } from './workspace-main';

export function SettingsWorkspace({ children }: { children: ReactNode }) {
  const { company, can, access } = useCompany();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const base = `/companies/${company.company_id}`;
  const isSettings = pathname.startsWith(`${base}/settings/`);
  const [returnTo, setReturnTo] = useState(base);
  const [compact, setCompact] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const search = searchParams.toString();
  const workspacePath = search ? `${pathname}?${search}` : pathname;
  if (!isSettings && returnTo !== workspacePath) setReturnTo(workspacePath);

  const categories = visibleSettingsCategories(can, access);
  const active = activeSettingsCategory(company.company_id, pathname, categories);
  const toggleLabel = compact ? 'باز کردن فهرست تنظیمات' : 'جمع کردن فهرست تنظیمات';

  function navigation(mobile: boolean) {
    const iconOnly = compact && !mobile;
    return <nav aria-label="ناوبری تنظیمات" className="flex flex-col gap-1" id={mobile ? undefined : 'settings-desktop-navigation'}>
      <Link href={returnTo} onClick={() => setMobileOpen(false)} aria-label="بازگشت به فضای کاری" title={iconOnly ? 'بازگشت به فضای کاری' : undefined}
        className={cn('mb-3 flex min-h-11 items-center gap-2 rounded-control text-xs text-muted motion-safe:transition-colors motion-control hover:bg-primary-soft hover:text-primary', iconOnly ? 'justify-center' : 'px-2')}>
        <ArrowRightIcon size={18} aria-hidden className="shrink-0" />
        <span className={iconOnly ? 'sr-only' : undefined}>بازگشت به فضای کاری</span>
      </Link>
      {!iconOnly && !mobile && <h2 className="px-2 pb-1 text-sm font-medium">تنظیمات</h2>}
      {categories.map(category => {
        const Icon = settingsCategoryIcons[category.id];
        const selected = active?.id === category.id;
        return <Link key={category.id} href={settingsCategoryHref(company.company_id, category.id)} onClick={() => setMobileOpen(false)}
          aria-label={category.label} aria-current={selected ? 'page' : undefined} title={iconOnly ? category.label : undefined}
          className={cn('flex min-h-11 items-center rounded-control text-sm motion-safe:transition-colors motion-control', iconOnly ? 'justify-center' : 'gap-2.5 px-2', selected ? 'bg-primary-soft font-medium text-primary' : 'text-muted hover:bg-primary-soft hover:text-foreground')}>
          <Icon size={18} aria-hidden className="shrink-0" />
          <span className={iconOnly ? 'sr-only' : 'min-w-0 leading-snug'}>{category.label}</span>
        </Link>;
      })}
    </nav>;
  }

  return <div className={cn('min-w-0', isSettings && 'grid items-start lg:grid-cols-[auto_minmax(0,1fr)]')}>
    {isSettings && <>
      <aside className={cn('hidden h-[calc(100dvh-4rem)] shrink-0 flex-col overflow-hidden border-e border-border bg-canvas lg:sticky lg:top-16 lg:flex motion-safe:transition-[width] motion-navigation', compact ? 'w-16' : 'w-56')}>
        <div className="min-h-0 flex-1 overflow-y-auto p-2.5">{navigation(false)}</div>
        <div className="border-t border-border p-2.5">
          <Button variant="ghost" className={cn('w-full justify-start gap-2 px-2 text-xs text-muted', compact && 'justify-center px-0')} aria-label={toggleLabel} aria-expanded={!compact} aria-controls="settings-desktop-navigation" onClick={() => setCompact(value => !value)} icon={<SidebarSimpleIcon size={18} aria-hidden />}>
            {!compact && toggleLabel}
          </Button>
        </div>
      </aside>
      <div className="flex items-center gap-2 border-b border-border bg-surface px-4 py-2 lg:hidden">
        <Button variant="secondary" aria-label="منوی تنظیمات" aria-haspopup="dialog" aria-expanded={mobileOpen} icon={<GearSixIcon size={18} aria-hidden />} onClick={() => setMobileOpen(true)}>تنظیمات</Button>
        {active && <span className="min-w-0 truncate text-sm text-muted">{active.label}</span>}
      </div>
      <Dialog open={mobileOpen} onClose={() => setMobileOpen(false)} title="تنظیمات" placement="start" icon={<GearSixIcon size={20} aria-hidden />}>
        {navigation(true)}
      </Dialog>
    </>}
    <WorkspaceMain>{children}</WorkspaceMain>
  </div>;
}
