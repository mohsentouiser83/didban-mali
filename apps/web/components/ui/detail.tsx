import type { ReactNode } from 'react';
import { ArrowLeftDownIcon as ArrowDownLeftIcon } from '@solar-icons/react/linear/arrow-left-down';
import { ArrowRightUpIcon as ArrowUpRightIcon } from '@solar-icons/react/linear/arrow-right-up';
import { RefreshIcon as ArrowsClockwiseIcon } from '@solar-icons/react/linear/refresh';
import { TransferHorizontalIcon as ArrowsLeftRightIcon } from '@solar-icons/react/linear/transfer-horizontal';
import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { CaseRoundIcon as BriefcaseIcon } from '@solar-icons/react/line-duotone/case-round';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CalendarIcon as CalendarBlankIcon } from '@solar-icons/react/line-duotone/calendar';
import { CalendarMarkIcon as CalendarDotsIcon } from '@solar-icons/react/line-duotone/calendar-mark';
import { CheckCircleIcon } from '@solar-icons/react/line-duotone/check-circle';
import { ClockCircleIcon as ClockIcon } from '@solar-icons/react/line-duotone/clock-circle';
import { HistoryIcon as ClockCounterClockwiseIcon } from '@solar-icons/react/line-duotone/history';
import { CoinsIcon } from '@solar-icons/react/line-duotone/coins';
import { CardIcon as CreditCardIcon } from '@solar-icons/react/line-duotone/card';
import { DownloadMinimalisticIcon as DownloadSimpleIcon } from '@solar-icons/react/linear/download-minimalistic';
import { EqualIcon as EqualsIcon } from '@solar-icons/react/linear/equal';
import { FileIcon } from '@solar-icons/react/line-duotone/file';
import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/line-duotone/document-text';
import { DocumentsIcon as FilesIcon } from '@solar-icons/react/line-duotone/documents';
import { FingerprintIcon } from '@solar-icons/react/line-duotone/fingerprint';
import { SettingsIcon as GearSixIcon } from '@solar-icons/react/bold-duotone/settings';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { BoltIcon as LightningIcon } from '@solar-icons/react/line-duotone/bolt';
import { LinkMinimalisticIcon as LinkSimpleIcon } from '@solar-icons/react/linear/link-minimalistic';
import { ListUnorderedIcon as ListBulletsIcon } from '@solar-icons/react/linear/list-unordered';
import { MagnifierIcon as MagnifyingGlassIcon } from '@solar-icons/react/linear/magnifier';
import { MapPointIcon as MapPinIcon } from '@solar-icons/react/line-duotone/map-point';
import { MegaphoneIcon } from '@solar-icons/react/line-duotone/megaphone';
import { ClipboardPenIcon as NotePencilIcon } from '@solar-icons/react/line-duotone/clipboard-pen';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { BillListIcon as ReceiptIcon } from '@solar-icons/react/line-duotone/bill-list';
import { LayersIcon as StackIcon } from '@solar-icons/react/line-duotone/layers';
import { TagIcon } from '@solar-icons/react/line-duotone/tag';
import { StopwatchIcon as TimerIcon } from '@solar-icons/react/line-duotone/stopwatch';
import { UserCircleIcon } from '@solar-icons/react/bold-duotone/user-circle';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { BoxMinimalisticIcon as WarehouseIcon } from '@solar-icons/react/line-duotone/box-minimalistic';
import { CloseCircleIcon as XCircleIcon } from '@solar-icons/react/line-duotone/close-circle';

import { cn } from '@/lib/cn';
import { DetailField } from './field';
import { MetricValue } from './metric-card';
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
    <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4 motion-surface not-has-[a,button]:hidden max-sm:[&>*]:max-w-full">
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
            <MetricValue value={amount}>
              <bdi className="text-xl font-semibold tabular-nums text-primary wrap-anywhere @min-[42rem]:text-[28px]">{amount} {unit && <span className="text-sm font-normal">{unit}</span>}</bdi>
            </MetricValue>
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
    <div className="min-w-0 space-y-3 motion-surface">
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
