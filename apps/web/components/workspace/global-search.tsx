'use client';

import { MagnifierIcon as MagnifyingGlassIcon } from '@solar-icons/react/linear/magnifier';
import { NotebookBookmarkIcon as NotebookIcon } from '@solar-icons/react/bold-duotone/notebook-bookmark';
import { useNavigationRouter as useRouter } from '@/components/ui/navigation-motion';
import { useEffect, useId, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { SearchInput } from '@/components/ui/field';
import { useResource } from '@/hooks/use-resource';
import { journalsApi } from '@/lib/api/journals';
import { cn } from '@/lib/cn';
import { formatDate } from '@/lib/format';
import { normalizeNavigationSearch, settingsEntries, settingsHref, settingsEntryAllowed } from '@/lib/settings-catalog';

import { useCompany } from './company-access-provider';
import { workspaceLinks } from './workspace-navigation';

function normalize(value: string) {
  return value.trim().replace(/ي/g, 'ی').replace(/ك/g, 'ک').replace(/\u200c/g, ' ').toLowerCase();
}

export function navigationCommands(companyId: string, can: ReturnType<typeof useCompany>['can'], access: ReturnType<typeof useCompany>['access']) {
  return [
      ...workspaceLinks(companyId, can).filter(entry => entry.allowed).flatMap(entry => [
        { href: entry.href, label: entry.label, description: '', keywords: [entry.label, ...(entry.keywords ?? []), ...(entry.sections ?? []).filter(section => section.allowed && section.href === entry.href).map(section => section.label)] },
        ...(entry.searchSections ?? entry.sections ?? []).filter(section => section.allowed && section.href !== entry.href).map(section => ({
          href: section.href, label: section.label, description: entry.label,
          keywords: [section.label, ...(section.keywords ?? []), ...(entry.sections ?? []).filter(group => group.href === section.href).map(group => group.label)],
        })),
      ]),
      ...settingsEntries.filter((entry) => settingsEntryAllowed(entry, can, access)).map((entry) => ({
        href: settingsHref(companyId, entry), label: entry.label,
        description: entry.description, keywords: [entry.label, entry.description, ...entry.keywords],
      })),
    ];
}

export function GlobalSearch() {
  const { company, can, access } = useCompany();
  const router = useRouter();
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [debounced, setDebounced] = useState('');
  const [selected, setSelected] = useState(0);
  const term = normalize(query);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(term), 250);
    return () => window.clearTimeout(timer);
  }, [term]);

  const recordTerm = open && debounced === term && term.length >= 2 && can('journals', 'view') ? term : null;
  const records = useResource(
    recordTerm ? `search-journals:${company.company_id}:${recordTerm}` : null,
    (signal) => journalsApi.list(company.company_id, { search: recordTerm!, offset: 0, limit: 6 }, signal),
  );
  const navigationTerm = normalizeNavigationSearch(query);
  const pages = navigationTerm ? navigationCommands(company.company_id, can, access)
    .filter(entry => entry.keywords.some(keyword => normalizeNavigationSearch(keyword).includes(navigationTerm))).slice(0, 8) : [];
  const journalResults = (records.data ?? []).map((journal) => ({
    href: `/companies/${company.company_id}/journals/${journal.id}`,
    label: journal.number ?? journal.provisional_number,
    description: [journal.description, formatDate(journal.document_date)].filter(Boolean).join(' · '),
  }));
  const results = [...pages, ...journalResults];
  const active = Math.min(selected, Math.max(0, results.length - 1));

  function close() {
    setOpen(false);
    setQuery('');
    setDebounced('');
    setSelected(0);
  }

  function go(href: string) {
    close();
    router.push(href);
  }

  return (
    <>
      <Button variant="ghost" className="rounded-full px-0 text-muted hover:text-foreground" aria-label="جست‌وجو" aria-haspopup="dialog"
        onClick={() => setOpen(true)} icon={<MagnifyingGlassIcon size={20} aria-hidden />}>
      </Button>
      <Dialog open={open} onClose={close} size="lg" title="جست‌وجو" description={company.name}>
        <div className="flex flex-col gap-3">
          <SearchInput label="جست‌وجو در صفحات و اسناد" id={`${listId}-input`} role="combobox" data-initial-focus
            aria-expanded={results.length > 0} aria-controls={listId} aria-autocomplete="list"
            aria-activedescendant={results.length ? `${listId}-${active}` : undefined}
            value={query} maxLength={120} placeholder="عنوان صفحه یا شماره و شرح سند"
            onChange={(event) => { setQuery(event.target.value); setSelected(0); }}
            onKeyDown={(event) => {
              if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                if (results.length) setSelected((active + (event.key === 'ArrowDown' ? 1 : results.length - 1)) % results.length);
              } else if (event.key === 'Enter' && results[active]) {
                event.preventDefault();
                go(results[active].href);
              }
            }} />
          <div id={listId} role="listbox" aria-label="نتایج جست‌وجو" className="flex flex-col gap-1">
            {results.map((result, index) => (
              <div key={result.href} id={`${listId}-${index}`} role="option" aria-selected={index === active}
                className={cn('flex min-h-11 cursor-pointer items-center gap-3 rounded-control px-3 py-2 motion-press', index === active ? 'bg-primary-soft' : 'hover:bg-field')}
                onMouseDown={(event) => event.preventDefault()} onClick={() => go(result.href)}>
                {index >= pages.length ? <NotebookIcon size={18} className="shrink-0 text-primary" aria-hidden /> : null}
                <span className="min-w-0">
                  <bdi className="block wrap-anywhere text-sm font-medium">{result.label}</bdi>
                  {result.description ? <span className="block text-xs text-muted">{result.description}</span> : null}
                </span>
              </div>
            ))}
          </div>
          {term && (records.loading || term !== debounced) ? <p role="status" className="text-sm text-muted">در حال جست‌وجو</p>
            : records.error ? <p role="alert" className="text-sm text-danger">جست‌وجوی اسناد انجام نشد.</p>
              : term && !results.length ? <p role="status" className="text-sm text-muted">نتیجه‌ای پیدا نشد.</p> : null}
        </div>
      </Dialog>
    </>
  );
}
