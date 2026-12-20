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
import { PercentIcon } from '@phosphor-icons/react/dist/csr/Percent';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useId, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { orderIcons } from '@/components/trade/order-icons';
import { cn } from '@/lib/cn';

import { useCompany } from './company-access-provider';

type WorkspaceSection = { href: string; label: string; allowed: boolean };
type WorkspaceItem = WorkspaceSection & {
  icon: typeof HouseIcon;
  keywords?: string[];
  sections?: WorkspaceSection[];
  direct?: boolean;
};

export function workspaceLinks(companyId: string, can: (module: string, action: string) => boolean, allBranches = false): WorkspaceItem[] {
  const base = `/companies/${companyId}`;
  const view = (...modules: string[]) => modules.every(module => can(module, 'view'));
  const section = (path: string, label: string, allowed = true): WorkspaceSection => ({ href: `${base}/${path}`, label, allowed });
  return [
    { href: base, label: 'میز کار', icon: HouseIcon, allowed: true },
    { ...section('journals', 'اسناد حسابداری', view('journals')), icon: NotebookIcon, sections: [
      section('journals', 'فهرست اسناد'), section('journals/adjustments', 'تعدیلات دوره'),
    ] },
    { ...section('purchases', 'خرید', view('purchasing')), icon: orderIcons.purchase, sections: [
      section('purchases', 'سفارش‌های خرید'),
      section('purchases/requisitions', 'درخواست‌های خرید', view('inventory')),
      section('purchases/open-items', 'بدهی‌های باز', view('settlements')),
      section('purchases/settlements', 'پرداخت‌ها', view('settlements')),
    ] },
    { ...section('sales', 'فروش', view('sales')), icon: orderIcons.sale, sections: [
      section('sales', 'سفارش‌های فروش'), section('sales/quotes', 'پیشنهاد‌های فروش'),
      section('sales/commercial/contract', 'قرارداد‌ها', view('counterparties')),
      section('sales/commercial/price', 'قیمت‌گذاری', view('items')),
      section('sales/commercial/credit', 'سقف اعتبار', view('counterparties')),
      section('sales/commercial/credit-group', 'سقف گروه اعتباری', allBranches),
      section('sales/open-items', 'مطالبات باز', view('settlements')),
      section('sales/settlements', 'دریافت‌ها', view('settlements')),
    ] },
    { ...section('inventory', 'انبار', view('inventory')), icon: ArchiveBoxIcon, sections: [
      section('inventory', 'موجودی انبار'),
      section('inventory/cardex', 'کاردکس کالا'),
      section('inventory/planning', 'پیشنهاد تأمین'),
      section('inventory/watch', 'پایش موجودی'),
      section('inventory/operations/counts', 'انبارگردانی'),
      section('inventory/operations/valuation', 'کاهش ارزش و برگشت'),
      section('inventory/operations/consignment', 'کالای امانی'),
      section('inventory/operations/costs', 'هزینه‌های خرید و حمل'),
      section('inventory/operations/branch-transfer', 'انتقال بین شعب'),
      section('inventory/operations/promotion', 'کالای تبلیغاتی'),
    ] },
    { ...section('treasury', 'خزانه‌داری', view('treasury')), icon: WalletIcon, sections: [
      section('treasury', 'انتقال وجوه'), section('treasury/liquidity', 'نقدینگی', view('reports')),
      section('treasury/activity', 'گردش حساب‌ها', view('reports')),
      section('treasury/operations/cash-count', 'شمارش صندوق', view('cashboxes')),
      section('treasury/operations/bank-fee', 'کارمزد بانکی', view('bank_accounts')),
      section('treasury/operations/petty-funding', 'تأمین تنخواه', view('payroll')),
      section('treasury/operations/petty-expense', 'هزینه از تنخواه', view('payroll')),
      section('treasury/operations/petty-return', 'برگشت مانده تنخواه', view('payroll')), section('treasury/checks', 'چک‌ها'),
      section('treasury/channels', 'کانال‌های پرداخت'), section('treasury/exchange', 'ارز و تسعیر'),
      section('treasury/commitments', 'تسهیلات و ضمانت‌نامه‌ها'),
    ] },
    { ...section('reconciliation', 'مغایرت‌گیری', view('reconciliation')), icon: BankIcon, sections: [
      section('reconciliation', 'تراکنش‌های بانکی'),
      section('reconciliation/bank-status', 'وضعیت حساب‌های بانکی', view('bank_accounts')),
      section('reconciliation/inventory', 'موجودی و دفتر کل', view('reports', 'inventory')),
      section('reconciliation/receipt', 'مطالبات و دفتر کل', view('reports', 'sales', 'settlements', 'counterparties')),
      section('reconciliation/payment', 'بدهی‌ها و دفتر کل', view('reports', 'purchasing', 'settlements', 'counterparties')),
    ] },
    { ...section('payroll', 'حقوق و دستمزد', view('payroll')), icon: UsersThreeIcon,
      keywords: ['پرسنل', 'کارمندان', 'کارمند'], sections: [
        section('payroll', 'پرسنل و حقوق'), section('payroll/deductions/insurance', 'فهرست بیمه حقوق'),
      section('payroll/deductions/tax', 'فهرست مالیات حقوق'),
      ] },
    { ...section('fixed-assets', 'دارایی‌های ثابت', view('fixed_assets')), icon: BuildingsIcon, sections: [
      section('fixed-assets', 'دفتر دارایی‌ها'), section('fixed-assets/categories', 'گروه‌های دارایی'),
      section('fixed-assets/reconciliation', 'تطبیق با دفتر کل', view('reports')),
    ] },
    { ...section('budgets', 'بودجه و تعهدات', view('budgets')), icon: ChartPieSliceIcon },
    { ...section('tax', 'مالیات', view('tax')), icon: PercentIcon, sections: [
      section('tax', 'نمای کلی مالیات'), section('tax/rates', 'قواعد ارزش افزوده'),
      section('tax/fiscal-comparisons', 'تطبیق سامانه مؤدیان', view('journals') && (view('sales') || view('purchasing'))),
      section('tax/vat-reconciliation', 'تطبیق ارزش افزوده', view('journals', 'reports', 'reconciliation')),
    ] },
    { ...section('reports', 'گزارش‌ها', view('reports')), icon: ChartBarIcon, direct: true, sections: [
      section('reports/financial-review', 'تحلیل مالی'), section('reports/studio', 'گزارش‌ها و داشبورد‌های سفارشی'),
    ] },
  ];
}

export function WorkspaceNavigation({ mobile = false }: { mobile?: boolean }) {
  const { company, can, access } = useCompany();
  const pathname = usePathname();
  const base = `/companies/${company.company_id}`;
  const items = workspaceLinks(company.company_id, can, access?.branch_scope==='all');

  const [open, setOpen] = useState(false);
  const [compact, setCompact] = useState(false);
  const submenuId = useId();
  const [disclosures, setDisclosures] = useState<Record<string, { path: string; expanded: boolean }>>({});

  const toggleLabel = compact ? 'باز کردن فهرست کامل بخش‌ها' : 'جمع کردن فهرست بخش‌ها';
  const links = (
    <nav id={mobile ? undefined : 'workspace-desktop-navigation'} aria-label="میز کار شرکت" className="flex flex-col gap-1">
      {items.filter(({ allowed }) => allowed).map(({ href, label, icon: Icon, sections, direct }, index) => {
        const active = pathname === href || (href !== base && pathname.startsWith(`${href}/`));
        const children = sections?.filter(section => section.allowed) ?? [];
        const grouped = children.length > 1 || (direct && children.length > 0);
        const disclosure = disclosures[href];
        const expanded = (!compact || mobile) && (disclosure?.path === pathname ? disclosure.expanded : active);
        const id = `${submenuId}-${index}`;
        const current = children.filter(section => pathname === section.href || pathname.startsWith(`${section.href}/`))
          .sort((a, b) => b.href.length - a.href.length)[0]?.href;
        const toggle = () => {
          if (compact && !mobile) setCompact(false);
          setDisclosures(previous => ({ ...previous, [href]: { path: pathname, expanded: !expanded } }));
        };
        const rowStyles = cn('relative flex min-h-11 items-center rounded-control text-sm transition-colors motion-control',
          active ? 'bg-primary-soft font-medium text-primary' : 'text-muted hover:bg-primary-soft hover:text-foreground',
          !mobile && compact ? 'mx-auto size-11 justify-center' : 'gap-3 px-3');
        const rowContent = <>
          <Icon aria-hidden size={19} weight={active ? 'duotone' : 'regular'} className="shrink-0" />
          <span className={!mobile && compact ? 'sr-only' : 'min-w-0 flex-1 truncate text-start'}>{label}</span>
        </>;
        const link = <Link href={href} aria-current={active && (!grouped || !current) ? 'page' : undefined}
          aria-label={label} title={!mobile && compact ? label : undefined}
          onClick={mobile ? () => setOpen(false) : undefined} className={rowStyles}>{rowContent}</Link>;
        if (!grouped) return <div key={href}>{link}</div>;
        const caret = <CaretDownIcon aria-hidden size={14} className={cn('shrink-0 motion-safe:transition-transform motion-navigation', expanded && 'rotate-180')} />;
        return <div key={href}>
          {direct && (!compact || mobile) ? <div className="flex items-center gap-1">
            <div className="min-w-0 flex-1">{link}</div>
            <Button variant="ghost" className="size-11 shrink-0 gap-0 px-0 text-muted" aria-label={`بخش‌های ${label}`} aria-expanded={expanded} aria-controls={id} onClick={toggle} icon={caret} />
          </div> : direct ? link : <Button variant="ghost" aria-label={label} aria-expanded={expanded} aria-controls={id}
            title={!mobile && compact ? label : undefined} className={cn(rowStyles, 'w-full justify-start', !mobile && compact && 'w-11 justify-center gap-0 px-0')}
            onClick={toggle}>
            {rowContent}{(!compact || mobile) && caret}
          </Button>}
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
