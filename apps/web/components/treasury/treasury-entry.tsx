import type { ReactNode } from 'react';
import { DocumentEntryLayout } from '@/components/ui/document-entry';
import { Panel } from '@/components/ui/panel';

type Props = {
  id: string;
  title: string;
  icon: ReactNode;
  summary: ReactNode;
  summaryLabel: string;
  busy: boolean;
  disabled?: boolean;
  submitLabel?: string;
  onClose: () => void;
  save: () => Promise<void>;
  children: ReactNode;
  lines?: ReactNode;
};

export function TreasuryEntry({ id, title, icon, summary, summaryLabel, busy, disabled, submitLabel = 'ثبت اولیه',
  onClose, save, children, lines }: Props) {
  return <DocumentEntryLayout title={title} icon={icon} onCancel={onClose} summary={summary} summaryLabel={summaryLabel}
    form={{ id, busy, disabled, submitLabel, onSubmit: event => {
      event.preventDefault();
      if (!busy && !disabled) void save();
    } }}>
    <Panel className="grid min-w-0 gap-3 @container" aria-label="مشخصات سند">
      {children}
    </Panel>
    {lines}
  </DocumentEntryLayout>;
}
