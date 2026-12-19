'use client';

import { CaretLeftIcon, GearSixIcon, MagnifyingGlassIcon } from '@phosphor-icons/react';
import Link from 'next/link';
import { useMemo, useState } from 'react';

import { Button } from '@/components/ui/button';
import { controlClasses } from '@/components/ui/field';
import { Dialog } from '@/components/ui/dialog';
import { settingsCategories, settingsEntries, settingsHref, settingsEntryAllowed } from '@/lib/settings-catalog';

import { useCompany } from './company-access-provider';

function normalize(value: string): string {
  return value.replace(/ي/g, 'ی').replace(/ك/g, 'ک').replace(/\u200c/g, ' ').trim().toLowerCase();
}

// Gear menu: instant search over authorized settings, grouped by category.
export function SettingsMenu() {
  const { company, can, loading, access } = useCompany();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');

  const authorized = useMemo(
    () => settingsEntries.filter((entry) => settingsEntryAllowed(entry,can,access?.branch_scope)),
    [can, access?.branch_scope],
  );
  const term = normalize(query);
  const matches = term
    ? authorized.filter((entry) =>
        [entry.label, entry.description, ...entry.keywords].some((text) => normalize(text).includes(term)),
      )
    : authorized;

  function close() {
    setOpen(false);
    setQuery('');
  }

  return (
    <>
      <Button
        variant="secondary"
        aria-label="تنظیمات"
        aria-haspopup="dialog"
        disabled={loading && authorized.length === 0}
        onClick={() => setOpen(true)}
        icon={<GearSixIcon size={20} aria-hidden />}
        className="px-0"
      >
        <span className="sr-only">تنظیمات</span>
      </Button>
      <Dialog
        open={open}
        onClose={close}
        size="lg"
        title="تنظیمات"
        description={company.name}
        icon={<GearSixIcon size={22} weight="duotone" />}
      >
        <div className="flex flex-col gap-5">
          <div className="relative">
            <label htmlFor="settings-search" className="sr-only">
              جستوجو در تنظیمات
            </label>
            <MagnifyingGlassIcon aria-hidden size={18} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-muted" />
            <input
              id="settings-search"
              type="search"
              data-initial-focus
              placeholder="جستوجو در تنظیمات"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              className={`${controlClasses} ps-10`}
            />
          </div>
          {matches.length === 0 ? (
            <p role="status" className="py-6 text-center text-sm text-muted">
              {authorized.length === 0 ? 'برای این شرکت تنظیمات مجازی ندارید.' : 'تنظیمی با این عبارت پیدا نشد.'}
            </p>
          ) : (
            settingsCategories.map((category) => {
              const entries = matches.filter((entry) => entry.category === category.id);
              if (entries.length === 0) return null;
              return (
                <section key={category.id} aria-labelledby={`settings-cat-${category.id}`}>
                  <h3 id={`settings-cat-${category.id}`} className="mb-2 text-sm font-medium">
                    {category.label}
                  </h3>
                  <ul className="grid gap-2 md:grid-cols-2">
                    {entries.map((entry) => (
                      <li key={entry.id}>
                        <Link
                          href={settingsHref(company.company_id, entry)}
                          onClick={close}
                          className="flex min-h-16 items-center justify-between gap-3 rounded-control border border-border px-4 py-3 transition-colors duration-(--duration-control) hover:border-lilac hover:bg-lilac-soft"
                        >
                          <span className="min-w-0">
                            <span className="block font-medium">{entry.label}</span>
                            <span className="block text-xs text-muted">{entry.description}</span>
                          </span>
                          <CaretLeftIcon aria-hidden size={16} className="shrink-0 text-muted" />
                        </Link>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })
          )}
        </div>
      </Dialog>
    </>
  );
}
