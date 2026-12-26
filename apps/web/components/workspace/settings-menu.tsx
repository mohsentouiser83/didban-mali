'use client';

import { AltArrowLeftIcon as CaretLeftIcon } from '@solar-icons/react/linear/alt-arrow-left';
import { SettingsIcon as GearSixIcon } from '@solar-icons/react/bold-duotone/settings';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { usePathname } from 'next/navigation';
import { useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { SearchInput } from '@/components/ui/field';
import { Popover } from '@/components/ui/popover';
import { cn } from '@/lib/cn';
import { activeSettingsCategory, normalizeNavigationSearch, settingsCategoryHref, settingsHref, visibleSettingsCategories } from '@/lib/settings-catalog';
import { settingsCategoryIcons, settingsEntryIcons } from './settings-icons';

import { useCompany } from './company-access-provider';

export function SettingsMenu() {
  const { company, can, loading, access } = useCompany();
  const pathname = usePathname();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [query, setQuery] = useState('');
  const searchRef = useRef<HTMLInputElement>(null);
  const categories = visibleSettingsCategories(can, access);
  const activeCategory = activeSettingsCategory(company.company_id, pathname, categories);
  const term = normalizeNavigationSearch(query);
  const matches = term ? categories.flatMap(category => category.entries
    .filter(entry => [entry.label, entry.description, ...entry.keywords, category.label].some(text => normalizeNavigationSearch(text).includes(term)))
    .map(entry => ({ ...entry, categoryLabel: category.label }))) : [];

  function close() {
    setAnchor(null);
  }

  return (
    <>
      <Button
        variant="ghost"
        aria-label="تنظیمات"
        aria-haspopup="dialog"
        aria-expanded={!!anchor}
        disabled={loading && categories.length === 0}
        onClick={(event) => {
          if (anchor) close();
          else {
            setQuery('');
            setAnchor(event.currentTarget);
          }
        }}
        icon={<GearSixIcon size={20} aria-hidden />}
        className="rounded-full px-0 text-muted hover:text-foreground"
      />
      {/* Keep the native popover mounted so its exit transition can finish. */}
      <Popover anchor={anchor} align="end" title="تنظیمات" description="مدیریت تنظیمات شرکت" onClose={close} width={520}
        className="rounded-2xl shadow-2xl" bodyClassName="py-0"
        icon={<span className="grid size-8 shrink-0 place-items-center rounded-xl bg-primary text-surface"><GearSixIcon size={16} aria-hidden /></span>}
        footer={<span className="block truncate px-1 text-xs text-muted">{company.name}</span>}>
        <div className="border-b border-border py-2.5">
          <label htmlFor="settings-search" className="mb-1.5 block text-xs font-medium">جست‌وجوی تنظیمات</label>
          <SearchInput ref={searchRef} id="settings-search" label="جست‌وجوی تنظیمات" placeholder="جست‌وجو در تنظیمات" value={query}
            onChange={(event) => setQuery(event.target.value)} />
        </div>
        {categories.length === 0 ? (
          <p role="status" className="py-6 text-center text-sm text-muted">برای این شرکت تنظیمات مجازی ندارید.</p>
        ) : !term ? (
          <nav aria-label="دسته‌های تنظیمات" className="grid max-h-[360px] grid-cols-1 gap-2 overflow-y-auto overscroll-contain py-2.5 sm:grid-cols-2">
            {categories.map(category => {
              const Icon = settingsCategoryIcons[category.id];
              const active = activeCategory?.id === category.id;
              return <Link key={category.id} href={settingsCategoryHref(company.company_id, category.id)} onClick={close}
                aria-current={active ? 'page' : undefined}
                className={cn('group/card flex min-h-[72px] min-w-0 items-start gap-2.5 rounded-xl border p-2.5 text-start motion-safe:transition-colors motion-control', active ? 'border-primary bg-primary-soft text-primary' : 'border-border bg-surface text-foreground hover:bg-field')}>
                <span className={cn('grid size-9 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary motion-safe:transition-colors motion-control group-hover/card:bg-primary group-hover/card:text-surface', active && 'bg-primary text-surface')}><Icon size={18} aria-hidden /></span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center justify-between gap-1 text-xs font-medium"><span>{category.label}</span><CaretLeftIcon size={13} aria-hidden className="shrink-0 text-muted" /></span>
                  <span className="mt-1 block text-xs font-normal leading-relaxed text-muted">{category.entries.slice(0, 3).map(entry => entry.label).join('، ')}</span>
                </span>
              </Link>;
            })}
          </nav>
        ) : matches.length === 0 ? (
          <div className="py-6 text-center text-sm text-muted" role="status">
            <p>تنظیمی با این عبارت پیدا نشد.</p>
            <Button variant="ghost" onClick={() => { setQuery(''); searchRef.current?.focus(); }}>پاک کردن جست‌وجو</Button>
          </div>
        ) : (
          <ul className="grid max-h-[360px] gap-1.5 overflow-y-auto overscroll-contain py-2.5">
            {matches.map(entry => {
              const Icon = settingsEntryIcons[entry.id] ?? settingsCategoryIcons[entry.category];
              const href = settingsHref(company.company_id, entry);
              return <li key={entry.id}>
                <Link href={href} onClick={close} aria-current={pathname === href ? 'page' : undefined}
                  className="group flex min-h-14 items-center gap-2.5 rounded-xl border border-border bg-surface p-2.5 text-start motion-safe:transition-colors motion-control hover:border-accent hover:bg-field">
                  <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><Icon size={16} aria-hidden /></span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-1.5 text-xs font-medium">
                      {entry.label}
                      {term && <span className="rounded-md bg-primary-soft px-1.5 py-0.5 text-[10px] text-primary">{entry.categoryLabel}</span>}
                    </span>
                    <span className="mt-0.5 block text-xs leading-relaxed text-muted">{entry.description}</span>
                  </span>
                  <CaretLeftIcon size={14} aria-hidden className="shrink-0 text-muted motion-safe:transition-colors motion-control group-hover:text-primary" />
                </Link>
              </li>;
            })}
          </ul>
        )}
      </Popover>
    </>
  );
}
