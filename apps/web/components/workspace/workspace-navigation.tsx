'use client';

import { ArchiveBoxIcon } from '@phosphor-icons/react/dist/csr/BoxArrowDown';
import { BankIcon } from '@phosphor-icons/react/dist/csr/Bank';
import { CaretDownIcon } from '@phosphor-icons/react/dist/csr/CaretDown';
import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import { HouseIcon } from '@phosphor-icons/react/dist/csr/House';
import { ListIcon } from '@phosphor-icons/react/dist/csr/List';
import { NotebookIcon } from '@phosphor-icons/react/dist/csr/Notebook';
import { WalletIcon } from '@phosphor-icons/react/dist/csr/Wallet';
import { UsersThreeIcon } from '@phosphor-icons/react/dist/csr/UsersThree';
import { BuildingsIcon } from '@phosphor-icons/react/dist/csr/Buildings';
import { ChartPieSliceIcon } from '@phosphor-icons/react/dist/csr/ChartPieSlice';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useId, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { orderIcons } from '@/components/trade/order-icons';
import { cn } from '@/lib/cn';
import { tradeSections } from '@/lib/trade-navigation';
import { bankingSections, settlementLists, treasuryRegisters } from '@/lib/treasury-navigation';

import { useCompany } from './company-access-provider';

type WorkspaceSection = { href: string; label: string; allowed: boolean; matchPaths?: string[] };
type WorkspaceItem = WorkspaceSection & {
  icon: typeof HouseIcon;
  keywords?: string[];
  sections?: WorkspaceSection[];
  searchSections?: WorkspaceSection[];
  direct?: boolean;
};

export function workspaceLinks(companyId: string, can: (module: string, action: string) => boolean): WorkspaceItem[] {
  const base = `/companies/${companyId}`;
  const view = (...modules: string[]) => modules.every(module => can(module, 'view'));
  const section = (path: string, label: string, allowed = true): WorkspaceSection => ({ href: `${base}/${path}`, label, allowed });
  const inventorySections = [
    section('inventory/receipts', 'رسید انبار'),
    section('inventory/issues', 'خروج انبار'),
    section('inventory/operations/counts', 'انبارگردانی'),
  ];
  const commerce = tradeSections(can);
  const registerSection = (group: { path: string; label: string; paths: string[] }) => ({
    ...section(`treasury/${group.path}`, group.label),
    matchPaths: group.paths.map(path => `${base}/treasury/${path}`),
  });
  const settlements = settlementLists(can).map(registerSection);
  const banking = bankingSections(can).map(registerSection);
  const registers = treasuryRegisters(can);
  const searchRegisters = (sections: typeof settlements) => registers
    .filter(register => sections.some(group => group.matchPaths.includes(`${base}/treasury/${register.path}`)))
    .map(register => section(`treasury/${register.path}`, register.label));
  return [
    { href: base, label: 'میز کار', icon: HouseIcon, allowed: true },
    { ...section('journals', 'اسناد حسابداری', view('journals')), icon: NotebookIcon, sections: [
      section('journals', 'فهرست اسناد'),
      section('journals/locks', 'بستن اسناد', view('periods')),
    ] },
    { ...section(commerce[0]?.path ?? 'trade', 'خرید و فروش', commerce.length > 0), icon: orderIcons.sale,
      matchPaths: [`${base}/sales`, `${base}/purchases`, `${base}/trade`],
      keywords: ['فاکتور خرید', 'فاکتور فروش', 'خرید کالا', 'خرید خدمات'],
      sections: commerce.map(item => ({
        ...section(item.path, item.label),
        matchPaths: item.path === 'trade/invoices'
          ? [`${base}/trade/invoices`, `${base}/trade/new`, `${base}/sales/invoices`, `${base}/purchases/invoices`, `${base}/purchases/services`]
          : item.path === 'trade/returns' ? [`${base}/trade/returns`, `${base}/sales/returns`, `${base}/purchases/returns`] : undefined,
      })),
    },
    { ...section('inventory', 'انبار', view('inventory')), icon: ArchiveBoxIcon,
      sections: inventorySections,
    },
    { ...section('treasury', 'دریافت و پرداخت', settlements.length > 0), icon: WalletIcon,
      matchPaths: settlements.flatMap(group => group.matchPaths),
      sections: settlements,
      searchSections: [...settlements.filter(group => group.matchPaths.length > 2), ...searchRegisters(settlements)],
    },
    { ...section('banking', 'بانکداری', banking.length > 0), icon: BankIcon,
      matchPaths: banking.flatMap(group => group.matchPaths),
      sections: banking,
      searchSections: [...banking.filter(group => group.href.endsWith('/operations')), ...searchRegisters(banking)],
    },
    { ...section(view('reconciliation') ? 'reconciliation' : 'reconciliation/fiscal-comparisons', 'مغایرت‌گیری', view('reconciliation') || (view('tax', 'journals') && (view('sales') || view('purchasing')))), icon: BankIcon, sections: [
      section('reconciliation', 'تراکنش‌های بانکی', view('reconciliation')),
      section('reconciliation/bank-status', 'وضعیت حساب‌های بانکی', view('reconciliation', 'bank_accounts')),
      section('reconciliation/inventory', 'موجودی و دفتر کل', view('reconciliation', 'reports', 'inventory')),
      section('reconciliation/receipt', 'مطالبات و دفتر کل', view('reconciliation', 'reports', 'sales', 'settlements', 'counterparties')),
      section('reconciliation/payment', 'بدهی‌ها و دفتر کل', view('reconciliation', 'reports', 'purchasing', 'settlements', 'counterparties')),
      section('reconciliation/fiscal-comparisons', 'تطبیق سامانه مؤدیان', view('tax', 'journals') && (view('sales') || view('purchasing'))),
      section('reconciliation/vat-reconciliation', 'تطبیق ارزش افزوده', view('reconciliation', 'tax', 'journals', 'reports')),
    ] },
    { ...section('payroll', 'حقوق و دستمزد', view('payroll')), icon: UsersThreeIcon,
      keywords: ['پرسنل', 'کارمندان', 'کارمند'], sections: [
        section('payroll', 'پرسنل و حقوق'), section('payroll/deductions/insurance', 'فهرست بیمه حقوق'),
      section('payroll/deductions/tax', 'فهرست مالیات حقوق'),
      ] },
    { ...section('fixed-assets', 'دارایی‌های ثابت', view('asset_register')), icon: BuildingsIcon, sections: [
      section('fixed-assets', 'دفتر دارایی‌ها'),
      section('fixed-assets/reconciliation', 'تطبیق با دفتر کل', view('asset_reconciliation', 'reports')),
    ] },
    { ...section('budgets', 'بودجه و تعهدات', view('budgets')), icon: ChartPieSliceIcon },
    { ...section('reports', 'گزارش‌ها', view('reports')), icon: ChartBarIcon, direct: true, sections: [
      section('reports/financial-review', 'تحلیل مالی'), section('reports/studio', 'گزارش‌ها و داشبورد‌های سفارشی'),
    ] },
  ];
}

export function WorkspaceNavigation({ mobile = false }: { mobile?: boolean }) {
  const { company, can } = useCompany();
  const pathname = usePathname();
  const base = `/companies/${company.company_id}`;
  const items = workspaceLinks(company.company_id, can);

  const [open, setOpen] = useState(false);
  const [compact, setCompact] = useState(false);
  const submenuId = useId();
  const [disclosures, setDisclosures] = useState<Record<string, { path: string; expanded: boolean }>>({});

  const toggleLabel = compact ? 'باز کردن فهرست کامل بخش‌ها' : 'جمع کردن فهرست بخش‌ها';
  const links = (
    <nav id={mobile ? undefined : 'workspace-desktop-navigation'} aria-label="میز کار شرکت" className="flex flex-col gap-1">
      {items.filter(({ allowed }) => allowed).map(({ href, label, icon: Icon, sections, direct, matchPaths }, index) => {
        const active = pathname === href || (href !== base && (matchPaths ?? [href])
          .some(path => pathname === path || pathname.startsWith(`${path}/`)));
        const children = sections?.filter(section => section.allowed) ?? [];
        const grouped = !direct && children.length > 1;
        const disclosure = disclosures[href];
        const expanded = (!compact || mobile) && (disclosure?.path === pathname ? disclosure.expanded : active);
        const id = `${submenuId}-${index}`;
        const current = children.flatMap(section => (section.matchPaths ?? [section.href])
          .filter(path => pathname === path || pathname.startsWith(`${path}/`))
          .map(path => ({ href: section.href, path })))
          .sort((a, b) => b.path.length - a.path.length)[0]?.href;
        const toggle = () => {
          if (compact && !mobile) setCompact(false);
          setDisclosures(previous => ({ ...previous, [href]: { path: pathname, expanded: !expanded } }));
        };
        const rowStyles = cn('relative flex min-h-11 items-center rounded-control text-sm transition-colors motion-control',
          (grouped || active) && 'font-medium',
          active ? 'bg-primary-soft text-primary' : 'text-muted hover:bg-primary-soft hover:text-foreground',
          !mobile && compact ? 'mx-auto size-11 justify-center' : 'gap-3 px-3');
        const rowContent = <>
          <Icon aria-hidden size={19} className="shrink-0" />
          <span className={!mobile && compact ? 'sr-only' : 'min-w-0 flex-1 truncate text-start'}>{label}</span>
        </>;
        if (!grouped) return <div key={href}>
          <Link href={href} aria-current={active ? 'page' : undefined}
            aria-label={label} title={!mobile && compact ? label : undefined}
            onClick={mobile ? () => setOpen(false) : undefined} className={rowStyles}>{rowContent}</Link>
        </div>;
        const caret = <CaretDownIcon aria-hidden size={14} className={cn('shrink-0 motion-safe:transition-transform motion-navigation', expanded && 'rotate-180')} />;
        return <div key={href}>
          <Button variant="ghost" aria-label={label} aria-expanded={expanded} aria-controls={id}
            title={!mobile && compact ? label : undefined} className={cn(rowStyles, 'w-full justify-start', !mobile && compact && 'w-11 justify-center gap-0 px-0')}
            onClick={toggle}>
            {rowContent}{(!compact || mobile) && caret}
          </Button>
          <div id={id} inert={!expanded} aria-hidden={!expanded}
            className={cn('grid motion-safe:transition-[grid-template-rows,opacity] motion-navigation',
              expanded ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0')}>
            <div className="min-h-0 overflow-hidden">
              <div className="ms-5 mt-1 flex flex-col gap-1 border-s border-border ps-2">
                {children.map(section => {
                  const selected = current === section.href;
                  return <Link key={section.href} href={section.href} aria-current={selected ? 'page' : undefined}
                    onClick={mobile ? () => setOpen(false) : undefined}
                    className={cn('flex min-h-11 items-center rounded-control px-3 py-1.5 text-sm leading-6 transition-colors motion-control', selected ? 'bg-primary-soft font-medium text-primary' : 'text-muted hover:bg-primary-soft hover:text-foreground')}>
                    {section.label}
                  </Link>;
                })}
              </div>
            </div>
          </div>
        </div>;
      })}
    </nav>
  );

  if (mobile) {
    return (
      <div className="md:hidden">
        <Button variant="ghost" className="rounded-full px-0 text-muted hover:text-foreground" aria-label="منوی میز کار" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)} icon={<ListIcon size={20} aria-hidden />}>
          <span className="sr-only">منوی میز کار</span>
        </Button>
        <Dialog open={open} onClose={() => setOpen(false)} title="میز کار شرکت" placement="start">
          {links}
        </Dialog>
      </div>
    );
  }

  return (
    <aside className={cn('hidden h-[calc(100dvh-4rem)] shrink-0 flex-col overflow-hidden border-e border-border bg-surface md:sticky md:top-16 md:z-[1] md:flex motion-safe:transition-[width] motion-navigation', compact ? 'w-16' : 'w-[256px] lg:w-[280px]')}>
      <div className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-2 py-4">
        {links}
      </div>
      <div className="flex shrink-0 border-t border-border p-2">
        <Button
          variant="ghost"
          className={cn(
            'size-11 shrink-0 gap-0 px-0 text-muted hover:bg-primary-soft hover:text-foreground',
            compact && 'mx-auto',
          )}
          aria-label={toggleLabel}
          aria-expanded={!compact}
          aria-controls="workspace-desktop-navigation"
          title={toggleLabel}
          icon={
            <svg aria-hidden className="size-5 rtl:rotate-180" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
              <rect x={3} y={3} width={18} height={18} rx={2} />
              <path d="M9 3v18" />
              <path d={compact ? 'm14 9 3 3-3 3' : 'm16 15-3-3 3-3'} />
            </svg>
          }
          onClick={() => setCompact((value) => !value)}
        />
      </div>
    </aside>
  );
}
