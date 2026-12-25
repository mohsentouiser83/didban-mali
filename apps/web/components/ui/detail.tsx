import type { ReactNode } from 'react';
import { ArrowDownLeftIcon } from '@phosphor-icons/react/dist/csr/ArrowDownLeft';
import { ArrowUpRightIcon } from '@phosphor-icons/react/dist/csr/ArrowUpRight';
import { ArrowsClockwiseIcon } from '@phosphor-icons/react/dist/csr/ArrowsClockwise';
import { ArrowsLeftRightIcon } from '@phosphor-icons/react/dist/csr/ArrowsLeftRight';
import { BankIcon } from '@phosphor-icons/react/dist/csr/Bank';
import { BriefcaseIcon } from '@phosphor-icons/react/dist/csr/Briefcase';
import { BuildingsIcon } from '@phosphor-icons/react/dist/csr/Buildings';
import { CalendarBlankIcon } from '@phosphor-icons/react/dist/csr/CalendarBlank';
import { CalendarDotsIcon } from '@phosphor-icons/react/dist/csr/CalendarDots';
import { CheckCircleIcon } from '@phosphor-icons/react/dist/csr/CheckCircle';
import { ClockIcon } from '@phosphor-icons/react/dist/csr/Clock';
import { ClockCounterClockwiseIcon } from '@phosphor-icons/react/dist/csr/ClockCounterClockwise';
import { CoinsIcon } from '@phosphor-icons/react/dist/csr/Coins';
import { CreditCardIcon } from '@phosphor-icons/react/dist/csr/CreditCard';
import { DownloadSimpleIcon } from '@phosphor-icons/react/dist/csr/DownloadSimple';
import { EqualsIcon } from '@phosphor-icons/react/dist/csr/Equals';
import { FileIcon } from '@phosphor-icons/react/dist/csr/File';
import { FileTextIcon } from '@phosphor-icons/react/dist/csr/FileText';
import { FilesIcon } from '@phosphor-icons/react/dist/csr/Files';
import { FingerprintIcon } from '@phosphor-icons/react/dist/csr/Fingerprint';
import { GearSixIcon } from '@phosphor-icons/react/dist/csr/GearSix';
import { HashIcon } from '@phosphor-icons/react/dist/csr/Hash';
import { LightningIcon } from '@phosphor-icons/react/dist/csr/Lightning';
import { LinkSimpleIcon } from '@phosphor-icons/react/dist/csr/LinkSimple';
import { ListBulletsIcon } from '@phosphor-icons/react/dist/csr/ListBullets';
import { MagnifyingGlassIcon } from '@phosphor-icons/react/dist/csr/MagnifyingGlass';
import { MapPinIcon } from '@phosphor-icons/react/dist/csr/MapPin';
import { MegaphoneIcon } from '@phosphor-icons/react/dist/csr/Megaphone';
import { NotePencilIcon } from '@phosphor-icons/react/dist/csr/NotePencil';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { PlusIcon } from '@phosphor-icons/react/dist/csr/Plus';
import { ReceiptIcon } from '@phosphor-icons/react/dist/csr/Receipt';
import { StackIcon } from '@phosphor-icons/react/dist/csr/Stack';
import { TagIcon } from '@phosphor-icons/react/dist/csr/Tag';
import { TimerIcon } from '@phosphor-icons/react/dist/csr/Timer';
import { UserCircleIcon } from '@phosphor-icons/react/dist/csr/UserCircle';
import { WalletIcon } from '@phosphor-icons/react/dist/csr/Wallet';
import { WarehouseIcon } from '@phosphor-icons/react/dist/csr/Warehouse';
import { XCircleIcon } from '@phosphor-icons/react/dist/csr/XCircle';

import { cn } from '@/lib/cn';
import { DetailField } from './field';
import { Panel } from './panel';

const icons = {
  date: CalendarBlankIcon,
  period: CalendarDotsIcon,
  time: ClockIcon,
  amount: CoinsIcon,
  account: BankIcon,
  branch: BuildingsIcon,
  person: UserCircleIcon,
  reference: HashIcon,
  version: FilesIcon,
  evidence: FileTextIcon,
  note: NotePencilIcon,
  type: TagIcon,
  source: ArrowUpRightIcon,
  destination: ArrowDownLeftIcon,
  balance: WalletIcon,
  difference: EqualsIcon,
  channel: CreditCardIcon,
  group: StackIcon,
  location: MapPinIcon,
  status: CheckCircleIcon,
  link: LinkSimpleIcon,
  download: DownloadSimpleIcon,
  edit: PencilSimpleIcon,
  add: PlusIcon,
  cancel: XCircleIcon,
  review: MagnifyingGlassIcon,
  automation: LightningIcon,
  history: ClockCounterClockwiseIcon,
  refresh: ArrowsClockwiseIcon,
  settings: GearSixIcon,
  warehouse: WarehouseIcon,
  contract: FileIcon,
  sales: MegaphoneIcon,
  work: BriefcaseIcon,
  schedule: TimerIcon,
  transfer: ArrowsLeftRightIcon,
  receipt: ReceiptIcon,
  fingerprint: FingerprintIcon,
  settingsList: ListBulletsIcon,
};

export function detailIcon(name: keyof typeof icons) {
  const Icon = icons[name];
  return <Icon size={18} aria-hidden />;
}

export type DetailValue = readonly [label: string, value: ReactNode, icon: keyof typeof icons];

export function DetailFields({ fields, className }: {
  fields: readonly DetailValue[];
  className?: string;
}) {
  return (
    <dl className={cn('grid min-w-0 grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-3', className)}>
      {fields.map(([label, value, icon]) => (
        <DetailField key={label} label={label} icon={detailIcon(icon)}>{value}</DetailField>
      ))}
    </dl>
  );
}

export function DetailActions({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4 not-has-[a,button]:hidden max-sm:[&>*]:max-w-full">
      {children}
    </div>
  );
}

export function DetailSummary({ label, amountLabel, amount, unit, extra, children }: {
  label: string;
  amountLabel: string;
  amount: string;
  unit?: string;
  extra?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Panel className="grid gap-4 bg-primary-soft @container" aria-label={label}>
      <div className="grid items-center gap-4 @min-[42rem]:grid-cols-[minmax(0,1fr)_auto]">
        {children}
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-4 border-t border-accent/30 pt-3 @min-[42rem]:flex-col @min-[42rem]:items-end @min-[42rem]:border-t-0 @min-[42rem]:border-s @min-[42rem]:ps-8 @min-[42rem]:pt-0">
          <div className="grid min-w-0 gap-1 @min-[42rem]:max-w-80">
            <span className="text-sm text-muted">{amountLabel}</span>
            <bdi className="text-xl font-semibold tabular-nums text-primary wrap-anywhere @min-[42rem]:text-[28px]">{amount} {unit && <span className="text-sm font-normal">{unit}</span>}</bdi>
          </div>
          {extra}
        </div>
      </div>
    </Panel>
  );
}

export function DetailIdentity({ reference, status, title, date, location, version }: {
  reference: string;
  status: ReactNode;
  title: string;
  date: string;
  location?: ReactNode;
  version: string;
}) {
  return (
    <div className="min-w-0 space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <bdi dir="ltr" className="font-mono text-sm font-medium text-primary">{reference}</bdi>
        {status}
      </div>
      <p className="text-xl leading-8 font-medium wrap-anywhere whitespace-pre-wrap">{title}</p>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted">
        <span className="inline-flex items-center gap-1.5">{detailIcon('date')}{date}</span>
        {location}
        <span className="inline-flex items-center gap-1.5">{detailIcon('version')}نسخهٔ {version}</span>
      </div>
    </div>
  );
}
