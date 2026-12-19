'use client';

import { ArchiveBoxIcon, BankIcon, ChartBarIcon, HouseIcon, ListIcon, NotebookIcon, PushPinIcon, PushPinSlashIcon, WalletIcon, UsersThreeIcon, BuildingsIcon, ChartPieSliceIcon, PercentIcon } from '@phosphor-icons/react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useState, useSyncExternalStore } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { orderIcons } from '@/components/trade/order-icons';
import { cn } from '@/lib/cn';
import { tradeOrderKind, tradeOrderPath } from '@/lib/trade-orders';

import { useCompany } from './company-access-provider';

const compactKey = 'didban:compact-navigation';

function subscribeCompact(listener: () => void) {
  window.addEventListener('didban:navigation-change', listener);
  return () => window.removeEventListener('didban:navigation-change', listener);
}

function useCompactNavigation() {
  return useSyncExternalStore(subscribeCompact, () => sessionStorage.getItem(compactKey) === 'true', () => false);
}

export function workspaceLinks(companyId: string, can: (module: string, action: string) => boolean) {
  const base = `/companies/${companyId}`;
  return [
    { href: base, label: 'میز کار', icon: HouseIcon, allowed: true },
    { href: `${base}/journals`, label: 'اسناد حسابداری', icon: NotebookIcon, allowed: can('journals', 'view') },
    ...(['purchase', 'sale'] as const).map((kind) => ({
      href: tradeOrderPath(companyId, kind), label: tradeOrderKind[kind].title,
      icon: orderIcons[kind], allowed: can(tradeOrderKind[kind].module, 'view'),
    })),
    { href: `${base}/inventory`, label: 'انبار', icon: ArchiveBoxIcon, allowed: can('inventory', 'view') },
    { href: `${base}/treasury`, label: 'خزانه‌داری', icon: WalletIcon, allowed: can('treasury', 'view') },
    { href: `${base}/reconciliation`, label: 'مغایرت‌گیری', icon: BankIcon, allowed: can('reconciliation', 'view') },
    { href: `${base}/payroll`, label: 'حقوق و دستمزد', icon: UsersThreeIcon, allowed: can('payroll', 'view') },
    { href: `${base}/fixed-assets`, label: 'دارایی‌های ثابت', icon: BuildingsIcon, allowed: can('fixed_assets', 'view') },
    { href: `${base}/budgets`, label: 'بودجه و تعهدات', icon: ChartPieSliceIcon, allowed: can('budgets', 'view') },
    { href: `${base}/tax`, label: 'مالیات', icon: PercentIcon, allowed: can('tax', 'view') },
    { href: `${base}/reports`, label: 'گزارش‌ها', icon: ChartBarIcon, allowed: can('reports', 'view') },
  ];
}

export function WorkspaceNavigation({ mobile = false }: { mobile?: boolean }) {
  const { company, can } = useCompany();
  const pathname = usePathname();
  const base = `/companies/${company.company_id}`;
  const items = workspaceLinks(company.company_id, can);

  const [open, setOpen] = useState(false);
  const compact = useCompactNavigation();
  const links = (
    <nav aria-label="میز کار شرکت" className="flex flex-col gap-1">
      {items.filter(({ allowed }) => allowed).map(({ href, label, icon: Icon }) => {
        const active = pathname === href || (href !== base && pathname.startsWith(`${href}/`));
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? 'page' : undefined}
            aria-label={label}
            title={!mobile && compact ? label : undefined}
            onClick={mobile ? () => setOpen(false) : undefined}
            className={cn(
              'inline-flex min-h-11 items-center gap-2 rounded-control px-3 text-sm transition-colors duration-(--duration-control)',
              active ? 'bg-primary-soft font-medium text-primary' : 'text-muted hover:bg-primary-soft hover:text-foreground',
              !mobile && 'overflow-hidden px-3.5',
            )}
          >
            <Icon aria-hidden size={19} weight={active ? 'duotone' : 'regular'} className="shrink-0" />
            <span className={cn('whitespace-nowrap', !mobile && 'motion-safe:transition-opacity motion-safe:duration-200', !mobile && compact && 'opacity-0 group-hover/sidebar:opacity-100 group-has-[:focus-visible]/sidebar:opacity-100')}>{label}</span>
          </Link>
        );
      })}
    </nav>
  );

  if (mobile) {
    return (
      <div className="md:hidden">
        <Button variant="ghost" className="px-0" aria-label="منوی میز کار" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)} icon={<ListIcon size={20} aria-hidden />}>
          <span className="sr-only">منوی میز کار</span>
        </Button>
        <Dialog open={open} onClose={() => setOpen(false)} title="میز کار شرکت" placement="start">
          {links}
        </Dialog>
      </div>
    );
  }

  return (
    <aside className={cn('group/sidebar hidden h-[calc(100dvh-4rem)] md:sticky md:top-16 md:z-[1] md:block motion-safe:transition-[width] motion-safe:duration-200', compact ? 'w-16' : 'w-[220px] lg:w-[236px]')}>
      <div className={cn(
        'absolute inset-y-0 start-0 flex flex-col gap-3 overflow-x-hidden overflow-y-auto bg-surface px-2 py-4 motion-safe:transition-[width,box-shadow] motion-safe:duration-200',
        compact
          ? 'w-16 group-hover/sidebar:w-[220px] group-hover/sidebar:shadow-lg group-has-[:focus-visible]/sidebar:w-[220px] group-has-[:focus-visible]/sidebar:shadow-lg lg:group-hover/sidebar:w-[236px] lg:group-has-[:focus-visible]/sidebar:w-[236px]'
          : 'w-[220px] lg:w-[236px]',
      )}>
        <Button
          variant="ghost"
          className="w-12 shrink-0 gap-0 self-start px-0"
          aria-label="ثابت نگه داشتن منو"
          aria-pressed={!compact}
          title={compact ? 'سنجاق کردن منو' : 'برداشتن سنجاق منو'}
          icon={compact ? <PushPinSlashIcon size={20} aria-hidden /> : <PushPinIcon size={20} weight="fill" aria-hidden />}
          onClick={() => {
            sessionStorage.setItem(compactKey, String(!compact));
            window.dispatchEvent(new Event('didban:navigation-change'));
          }}
        />
        {links}
      </div>
    </aside>
  );
}
