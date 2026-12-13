'use client';

import { ChartBarIcon, HouseIcon, NotebookIcon } from '@phosphor-icons/react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { orderIcons } from '@/components/trade/order-icons';
import { cn } from '@/lib/cn';
import { tradeOrderKind, tradeOrderPath } from '@/lib/trade-orders';

import { useCompany } from './company-access-provider';

export function WorkspaceNavigation() {
  const { company, can } = useCompany();
  const pathname = usePathname();
  const base = `/companies/${company.company_id}`;
  const items = [
    { href: base, label: 'میز کار', icon: HouseIcon, allowed: true },
    { href: `${base}/journals`, label: 'اسناد حسابداری', icon: NotebookIcon, allowed: can('journals', 'view') },
    ...(['purchase', 'sale'] as const).map((kind) => ({
      href: tradeOrderPath(company.company_id, kind), label: tradeOrderKind[kind].title,
      icon: orderIcons[kind], allowed: can(tradeOrderKind[kind].module, 'view'),
    })),
    { href: `${base}/reports`, label: 'گزارش‌ها', icon: ChartBarIcon, allowed: can('reports', 'view') },
  ];

  return (
    <nav aria-label="میز کار شرکت" className="flex flex-wrap gap-1 border-b border-border pt-3 pb-2 md:sticky md:top-16 md:flex-col md:border-b-0 md:pt-7">
      {items.filter(({ allowed }) => allowed).map(({ href, label, icon: Icon }) => {
        const active = pathname === href || (href !== base && pathname.startsWith(`${href}/`));
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? 'page' : undefined}
            className={cn(
              'inline-flex min-h-11 items-center gap-2 rounded-control px-3 text-sm transition-colors duration-(--duration-control)',
              active ? 'bg-primary-soft font-medium text-primary' : 'text-muted hover:bg-primary-soft hover:text-foreground',
            )}
          >
            <Icon aria-hidden size={19} weight={active ? 'duotone' : 'regular'} />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
