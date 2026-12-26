'use client';

import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { AltArrowDownIcon as CaretDownIcon } from '@solar-icons/react/linear/alt-arrow-down';
import { CheckIcon } from '@solar-icons/react/linear/check';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { UsersGroupTwoRoundedIcon as UsersIcon } from '@solar-icons/react/line-duotone/users-group-two-rounded';
import { useState } from 'react';

import { CreateCompanyDialog } from '@/components/companies/create-company-dialog';
import { Button, ButtonLink } from '@/components/ui/button';
import { OverlayPresence } from '@/components/ui/overlay-presence';
import { Popover } from '@/components/ui/popover';
import type { Company } from '@/lib/api/types';
import { cn } from '@/lib/cn';

import { headerSelectorClasses } from './header-control';

export function CompanySwitcher({ companies, active, canCreate, allowManufacturing }: {
  companies: Company[];
  active?: Company;
  canCreate: boolean;
  allowManufacturing: boolean;
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [creating, setCreating] = useState(false);

  return (
    <>
      <Button variant="secondary" className={cn(headerSelectorClasses, "justify-start gap-2")} aria-label={active ? `تغییر شرکت، ${active.name}` : 'شرکت‌ها'}
        title={active?.name} aria-haspopup="dialog" aria-expanded={!!anchor} onClick={event => setAnchor(anchor ? null : event.currentTarget)}>
        <BuildingsIcon size={18} className="shrink-0 text-muted" aria-hidden />
        <span className="min-w-0 flex-1 truncate text-start">{active?.name ?? 'شرکت‌ها'}</span>
        <CaretDownIcon size={16} className={cn("shrink-0 text-muted motion-safe:transition-transform motion-control", anchor && "rotate-180")} aria-hidden />
      </Button>
      <OverlayPresence>{anchor && (
        <Popover anchor={anchor} title="تغییر شرکت" onClose={() => setAnchor(null)} width={340} footer={canCreate ? (
          <div className="grid gap-1">
            <Button variant="ghost" className="justify-start px-2" icon={<PlusIcon size={18} aria-hidden />} onClick={() => { anchor.focus(); setAnchor(null); setCreating(true); }}>
              شرکت جدید
            </Button>
            <ButtonLink href="/settings/users" variant="ghost" className="justify-start px-2" onClick={() => setAnchor(null)} icon={<UsersIcon size={18} aria-hidden />}>
              مدیریت نصب
            </ButtonLink>
          </div>
        ) : undefined}>
          {companies.length ? (
            <ul className="grid gap-1">
              {companies.map(company => {
                const selected = company.company_id === active?.company_id;
                return (
                  <li key={company.company_id}>
                    <ButtonLink href={`/companies/${company.company_id}`} variant={selected ? 'soft' : 'ghost'}
                      aria-current={selected ? 'true' : undefined} onClick={() => setAnchor(null)}
                      className="w-full justify-start gap-2 px-2 text-foreground">
                      <BuildingsIcon size={18} className="shrink-0 text-muted" aria-hidden />
                      <span className="min-w-0 flex-1 break-words text-start">{company.name}</span>
                      {selected && <CheckIcon size={18} className="shrink-0 text-primary" aria-hidden />}
                    </ButtonLink>
                  </li>
                );
              })}
            </ul>
          ) : <p className="text-sm text-muted">هنوز شرکتی ندارید.</p>}
        </Popover>
      )}</OverlayPresence>
      {canCreate && <CreateCompanyDialog open={creating} onClose={() => setCreating(false)} allowManufacturing={allowManufacturing} />}
    </>
  );
}
