'use client';

import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { HistoryIcon as ClockCounterClockwiseIcon } from '@solar-icons/react/line-duotone/history';
import { AltArrowDownIcon as CaretDownIcon } from '@solar-icons/react/linear/alt-arrow-down';
import { UserCircleIcon } from '@solar-icons/react/bold-duotone/user-circle';
import { UsersGroupTwoRoundedIcon as UsersIcon } from '@solar-icons/react/line-duotone/users-group-two-rounded';
import { useState } from 'react';

import { Button, ButtonLink } from '@/components/ui/button';
import { IconCredits } from '@/components/ui/icon-credits';
import { OverlayPresence } from '@/components/ui/overlay-presence';
import { Popover } from '@/components/ui/popover';
import { Badge } from '@/components/ui/badge';
import type { Company, User } from '@/lib/api/types';
import { cn } from '@/lib/cn';

import { SignOutButton } from './sign-out-button';

export function AccountMenu({ user, company }: { user: User; company?: Company }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const name = user.display_name || user.email;
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const initials = parts.length > 1 ? `${parts[0][0]}${parts[1][0]}` : name.slice(0, 2);
  const avatar = <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-full bg-primary text-xs font-medium text-surface">{initials}</span>;

  function close() {
    setAnchor(null);
  }

  return <>
    <Button variant="ghost" className="group min-w-0 gap-1.5 rounded-full px-1 text-foreground hover:bg-field"
      aria-label={`حساب کاربری، ${name}`} aria-haspopup="dialog" aria-expanded={!!anchor}
      onClick={event => anchor ? close() : setAnchor(event.currentTarget)}>
      {avatar}
      <span className="hidden max-w-32 truncate text-sm font-medium lg:block">{name}</span>
      <CaretDownIcon size={14} aria-hidden className={cn('me-1 shrink-0 text-muted motion-safe:transition-transform motion-control', anchor && 'rotate-180')} />
    </Button>
    <OverlayPresence>{anchor && <Popover anchor={anchor} title={name} onClose={close} width={288} icon={avatar} className="rounded-2xl shadow-2xl"
      footer={<><SignOutButton /><IconCredits /></>}>
      <p dir="ltr" className="break-all text-start text-xs text-muted">{user.email}</p>
      {company && <div className="mt-3"><Badge tone="primary" icon={<BuildingsIcon size={13} aria-hidden />}><span className="max-w-48 truncate">{company.name}</span></Badge></div>}
      {(company || user.is_installation_admin) && <nav aria-label="حساب کاربری" className="mt-3 grid gap-1 border-t border-border pt-2">
        {company && <ButtonLink href={`/companies/${company.company_id}/settings/my-access`} variant="ghost" onClick={close}
          className="justify-start px-2 text-foreground" icon={<UserCircleIcon size={18} aria-hidden />}>دسترسی من</ButtonLink>}
        {!company && user.is_installation_admin && <ButtonLink href="/settings/system-logs" variant="ghost" onClick={close}
          className="justify-start px-2 text-foreground" icon={<ClockCounterClockwiseIcon size={18} aria-hidden />}>لاگ‌های سامانه</ButtonLink>}
        {user.is_installation_admin && <ButtonLink href="/settings/users" variant="ghost" onClick={close}
          className="justify-start px-2 text-foreground" icon={<UsersIcon size={18} aria-hidden />}>مدیریت نصب</ButtonLink>}
      </nav>}
    </Popover>}</OverlayPresence>
  </>;
}
