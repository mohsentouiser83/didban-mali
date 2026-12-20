'use client';

import { usePathname } from 'next/navigation';
import { ButtonLink } from '@/components/ui/button';
import { useCompany } from './company-access-provider';

export function WorkspaceSectionLinks({ label, entries }: { label: string; entries: readonly { path: string; label: string }[] }) {
  const { company } = useCompany();
  const pathname = usePathname();
  const base = `/companies/${company.company_id}`;
  return (
    <nav aria-label={label} className="flex flex-wrap gap-2">
      {entries.map(entry => {
        const href = `${base}/${entry.path}`;
        const active = pathname === href;
        return <ButtonLink key={href} href={href} aria-current={active ? 'page' : undefined} variant={active ? 'soft' : 'ghost'}>{entry.label}</ButtonLink>;
      })}
    </nav>
  );
}
