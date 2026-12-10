import {
  ArrowDownIcon, ArrowUpIcon, ArrowsLeftRightIcon, BankIcon, BooksIcon, CalendarBlankIcon, ChartLineUpIcon,
  ClipboardTextIcon, FilesIcon, PackageIcon, ReceiptIcon, ShoppingCartIcon, SquaresFourIcon,
  StorefrontIcon, UsersThreeIcon, WalletIcon, type Icon,
} from "@phosphor-icons/react";
import { builtInReports } from "./report-archive-catalog";

export interface NavigationItem {
  href: string;
  label: string;
  icon: Icon;
  matches?: string[];
  children?: NavigationItem[];
}

export interface NavigationGroup {
  label?: string;
  items: NavigationItem[];
}

export const navigationGroups: NavigationGroup[] = [
  { items: [{ href: "/", label: "داشبورد", icon: SquaresFourIcon }] },
  {
    label: "حسابداری",
    items: [
      {
        href: "/accounting", label: "اسناد حسابداری", icon: BooksIcon,
        children: [
          { href: "/accounting", label: "فهرست اسناد", icon: FilesIcon },
          { href: "/accounting/period-end", label: "بستن و افتتاح دوره", icon: CalendarBlankIcon },
        ],
      },
      {
        href: "/receivables", label: "خرید و فروش", icon: ShoppingCartIcon,
        children: [
          { href: "/commercial/proformas", label: "پیش‌فاکتورها", icon: FilesIcon },
          { href: "/receivables", label: "فاکتورهای فروش", icon: ReceiptIcon },
          { href: "/payables", label: "فاکتورهای خرید", icon: ShoppingCartIcon },
          { href: "/client-contracts", label: "قراردادهای پیمانکاری", icon: BooksIcon },
          { href: "/reconciliation/counterparties", label: "تطبیق طرف‌حساب‌ها", icon: ArrowsLeftRightIcon, matches: ["/reconciliation/counterparty"] },
        ],
      },
      {
        href: "/settlements", label: "دریافت و پرداخت", icon: ArrowsLeftRightIcon,
        children: [
          { href: "/settlements", label: "دریافت‌ها و پرداخت‌ها", icon: ArrowsLeftRightIcon },
          { href: "/settlements/cheques", label: "چک‌های صیادی", icon: ReceiptIcon },
          { href: "/settlements/petty-cash", label: "تنخواه‌گردانی", icon: WalletIcon },
          { href: "/reconciliation", label: "تطبیق بانک و دفتر", icon: BankIcon, matches: ["/reconciliation/bank"] },
        ],
      },
      {
        href: "/cashflow", label: "نقدینگی", icon: WalletIcon,
        children: [
          { href: "/cashflow", label: "نقدینگی دوره", icon: WalletIcon },
          { href: "/cashflow/forecast", label: "پیش‌بینی ۳۰روزه", icon: ChartLineUpIcon },
          { href: "/cashflow/scenarios", label: "سناریوهای نقدینگی", icon: FilesIcon },
        ],
      },
      {
        href: "/accounting/inventory", label: "انبار", icon: PackageIcon,
        children: [
          { href: "/accounting/inventory/receipts", label: "رسید انبار", icon: ArrowDownIcon },
          { href: "/accounting/inventory/issues", label: "خروج انبار", icon: ArrowUpIcon },
          { href: "/accounting/inventory/stocktaking", label: "انبارگردانی", icon: ClipboardTextIcon },
          { href: "/accounting/inventory/items", label: "کالاها و خدمات", icon: ShoppingCartIcon },
          { href: "/accounting/inventory/warehouses", label: "انبارها", icon: StorefrontIcon },
        ],
      },
      {
        href: "/payroll", label: "حقوق و دستمزد", icon: UsersThreeIcon,
        children: [
          { href: "/payroll/contracts", label: "قرارداد", icon: BooksIcon },
          { href: "/payroll", label: "لیست حقوق و فیش‌ها", icon: WalletIcon },
        ],
      },
      {
        href: "/moadian", label: "مؤدیان", icon: ReceiptIcon,
        matches: ["/moadian/transmissions", "/reconciliation/moadian"],
      },
    ],
  },
  {
    label: "گزارش‌ها",
    items: [
      {
        href: "/reports", label: "گزارش‌ها", icon: FilesIcon,
        matches: [
          "/reports/studio", "/reports/builder", "/accounting/journals",
          // The period cashflow report also has its own sidebar entry under liquidity.
          ...builtInReports.filter(({ href }) => href !== "/cashflow").map(({ href }) => href),
        ],
      },
    ],
  },
];

export const navigationDestinations = navigationGroups.flatMap((group) =>
  group.items.flatMap((item) => item.children ?? [item]),
);

export function isCurrentNavItem(itemHref: string, pathname: string) {
  const path = pathname.replace(/\/$/, "") || "/";
  const normalizedItemHref = itemHref.replace(/\/$/, "") || "/";
  if (path === normalizedItemHref) return true;
  const exact = navigationDestinations.find((item) => item.href === path);
  if (exact) return exact.href === itemHref;

  const active = navigationDestinations.find((item) =>
    item.matches?.some((match) => path === match || path.startsWith(match + "/")),
  ) ?? navigationDestinations
    .filter((item) => item.href !== "/" && path.startsWith(item.href + "/"))
    .reduce<NavigationItem | undefined>((best, item) =>
      !best || item.href.length > best.href.length ? item : best, undefined);
  return active?.href === itemHref;
}

export function isItemOrChildActive(item: NavigationItem, pathname: string): boolean {
  return item.children
    ? item.children.some((child) => isItemOrChildActive(child, pathname))
    : item.href === pathname || isCurrentNavItem(item.href, pathname);
}
