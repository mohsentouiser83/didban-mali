'use client';

import { BoxIcon as ArchiveBoxIcon } from '@solar-icons/react/bold-duotone/box';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { BoltIcon } from '@solar-icons/react/bold-duotone/bolt';
import { AltArrowDownIcon as CaretDownIcon } from '@solar-icons/react/linear/alt-arrow-down';
import { Chart2Icon as ChartBarIcon } from '@solar-icons/react/bold-duotone/chart-2';
import { HomeAngleIcon as HouseIcon } from '@solar-icons/react/bold-duotone/home-angle';
import { HamburgerMenuIcon as ListIcon } from '@solar-icons/react/linear/hamburger-menu';
import { NotebookBookmarkIcon as NotebookIcon } from '@solar-icons/react/bold-duotone/notebook-bookmark';
import { PanelRightCloseIcon } from '@solar-icons/react/linear/panel-right-close';
import { PanelRightOpenIcon } from '@solar-icons/react/linear/panel-right-open';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { UsersGroupRoundedIcon as UsersThreeIcon } from '@solar-icons/react/bold-duotone/users-group-rounded';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { PieChart2Icon as ChartPieSliceIcon } from '@solar-icons/react/bold-duotone/pie-chart-2';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { usePathname } from 'next/navigation';
import { useId, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { orderIcons } from '@/components/trade/order-icons';
import { cn } from '@/lib/cn';
import { tradeSections } from '@/lib/trade-navigation';
import { bankingSections, settlementLists, treasuryRegisters } from '@/lib/treasury-navigation';
import { dashboardHref } from '@/lib/workspace-navigation';

import { useCompany } from './company-access-provider';

type WorkspaceSection = { href: string; label: string; allowed: boolean; matchPaths?: string[]; keywords?: string[] };
type WorkspaceItem = WorkspaceSection & {
  icon: typeof HouseIcon;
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
  const banking = bankingSections(can);
  const treasury = [...settlementLists(can), ...banking].map(registerSection);
  const treasurySearch = [
    ...treasury.filter(group => group.matchPaths.length > 2),
    ...treasuryRegisters(can).map(register => section(`treasury/${register.path}`, register.label)),
    section('banking', 'بانکداری', banking.length > 0),
  ];
  return [
    { href: dashboardHref(companyId), label: 'میز کار', icon: HouseIcon, allowed: true },
    { ...section('journals', 'حسابداری', view('journals')), icon: NotebookIcon, keywords: ['اسناد حسابداری'], sections: [
      section('journals', 'فهرست اسناد'),
      {
        ...section('journals/open-close', 'استقرار اول دوره', can('journals', 'create')),
        keywords: ['افتتاحیه', 'مانده اولیه', 'مانده‌های افتتاحیه اولیه', 'مهاجرت', 'تراز افتتاحیه'],
      },
      section('journals/locks', 'بستن دوره مالی', view('periods')),
    ] },
    { ...section(commerce[0]?.path ?? 'trade', 'خرید و فروش', commerce.length > 0), icon: orderIcons.sale,
      matchPaths: [`${base}/sales`, `${base}/purchases`, `${base}/trade`],
      keywords: ['فاکتور خرید', 'فاکتور فروش', 'خرید کالا', 'خرید خدمات'],
      sections: commerce.map(item => ({
        ...section(item.path, item.label),
        matchPaths: item.path === 'purchases/invoices'
          ? [`${base}/purchases`]
          : item.path === 'sales/invoices' ? [`${base}/sales`]
          : item.path === 'trade/returns' ? [`${base}/trade/returns`, `${base}/sales/returns`, `${base}/purchases/returns`] : undefined,
      })),
    },
    { ...section('inventory', 'انبار', view('inventory')), icon: ArchiveBoxIcon,
      sections: inventorySections,
    },
    { ...section('treasury', 'دریافت و پرداخت', treasury.length > 0), icon: WalletIcon,
      matchPaths: treasury.flatMap(group => group.matchPaths),
      sections: treasury,
      searchSections: treasurySearch,
    },
    { ...section(view('reconciliation') ? 'reconciliation' : 'reconciliation/fiscal-comparisons', 'مغایرت‌گیری', view('reconciliation') || (view('tax', 'journals') && (view('sales') || view('purchasing')))), icon: BankIcon, sections: [
      section('reconciliation', 'تراکنش‌های بانکی', view('reconciliation')),
      section('reconciliation/bank-status', 'وضعیت حساب‌های بانکی', view('reconciliation', 'bank_accounts')),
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
      section('fixed-assets/purchases', 'فاکتور خرید دارایی', view('purchasing')),
      section('fixed-assets/sales', 'فروش دارایی', view('asset_retirement')),
      section('fixed-assets/opening', 'استقرار دارایی'),
      section('fixed-assets/depreciation', 'محاسبه استهلاک', view('asset_depreciation')),
    ] },
    { ...section('budgets', 'بودجه و تعهدات', view('budgets')), icon: ChartPieSliceIcon },
    { ...section('reports', 'گزارش‌ها', view('reports')), icon: ChartBarIcon, direct: true, sections: [
      section('reports/studio', 'گزارش‌ها و داشبورد‌های سفارشی'),
    ] },
    { ...section('finance-work/automation', 'خودکارسازی', view('finance_automation')), icon: BoltIcon, direct: true,
      keywords: ['خودکارسازی مالی', 'برنامه‌های خودکار', 'یادآوری وصول', 'یادآوری پرداخت', 'ارجاع سند'] },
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
        const path = href.split('?')[0];
        const active = pathname === path || (path !== base && (matchPaths ?? [path])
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
        const rowStyles = cn('relative flex min-h-11 items-center rounded-control text-sm motion-press',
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
                    className={cn('flex min-h-11 items-center rounded-control px-3 py-1.5 text-sm leading-6 motion-press', selected ? 'bg-primary-soft font-medium text-primary' : 'text-muted hover:bg-primary-soft hover:text-foreground')}>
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
            compact ? <PanelRightOpenIcon size={20} aria-hidden /> : <PanelRightCloseIcon size={20} aria-hidden />
          }
          onClick={() => setCompact((value) => !value)}
        />
      </div>
    </aside>
  );
}
