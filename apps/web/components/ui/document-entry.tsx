import { DisketteIcon as FloppyDiskIcon } from '@solar-icons/react/line-duotone/diskette';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import type { FormEventHandler, ReactNode } from 'react';

import { cn } from '@/lib/cn';
import { Button, ButtonLink } from './button';
import { FormMessage } from './field';
import { PageHeader } from './page-header';
import { Panel, PanelTitle } from './panel';

type EntryForm = {
  id: string;
  onSubmit: FormEventHandler<HTMLFormElement>;
  busy: boolean;
  disabled?: boolean;
  submitLabel?: string;
};

export function DocumentEntryLayout({ title, icon, back, onCancel, form, tabs, embedded, children }: {
  title?: string;
  embedded?: boolean;
  icon?: ReactNode;
  back?: string;
  onCancel?: () => void;
  form?: EntryForm;
  tabs?: ReactNode;
  children: ReactNode;
}) {
  const actions = <>
    {form && <Button type="submit" form={form.id} icon={<FloppyDiskIcon size={18} aria-hidden />}
      busy={form.busy} disabled={form.disabled} busyLabel="در حال ذخیره">
      {form.submitLabel ?? 'ذخیرهٔ پیش‌نویس'}
    </Button>}
    {onCancel ? <Button variant="cancel" disabled={form?.busy} onClick={onCancel}>انصراف</Button>
      : back && <ButtonLink href={back} variant="cancel">انصراف</ButtonLink>}
  </>;
  return (
    <div className="flex min-w-0 flex-col gap-3">
      {title && (embedded
        ? <PanelTitle icon={icon} actions={actions}>{title}</PanelTitle>
        : <PageHeader title={title} icon={icon} actions={actions} />)}
      {tabs}
      {form ? <form id={form.id} noValidate aria-busy={form.busy} onSubmit={form.onSubmit}
        className="flex min-w-0 flex-col gap-3 max-sm:pb-16">{children}</form> : children}
    </div>
  );
}

export function DocumentEntryFields({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn(
      'grid min-w-0 gap-2 sm:grid-cols-2 @min-[42rem]:grid-cols-[10.5rem_minmax(0,1fr)_minmax(0,2fr)]',
      className,
    )}>{children}</div>
  );
}

export function DocumentEntryLines({ id, title, add, error, before, children, totals }: {
  id: string;
  title: string;
  add?: { label: string; onClick: () => void; disabled?: boolean };
  error?: string;
  before?: ReactNode;
  children: ReactNode;
  totals?: ReactNode;
}) {
  return (
    <Panel id={id} tabIndex={-1} aria-labelledby={id + '-title'} aria-describedby={error ? id + '-error' : undefined}
      className="flex min-w-0 scroll-mt-28 flex-col gap-2 @container">
      <PanelTitle id={id + '-title'} actions={add && <Button id={id + '-add'} variant="soft"
        icon={<PlusIcon aria-hidden size={18} />} disabled={add.disabled} onClick={add.onClick}>{add.label}</Button>}>
        {title}
      </PanelTitle>
      {error && <div id={id + '-error'}><FormMessage>{error}</FormMessage></div>}
      {before}
      <ol className="divide-y divide-border">{children}</ol>
      {totals}
    </Panel>
  );
}

export function DocumentEntryRow({ label, className, describedBy, children }: {
  label: string;
  className: string;
  describedBy?: string;
  children: ReactNode;
}) {
  return (
    <li className="py-2 motion-surface [&_:is(button,input)]:scroll-mt-28 [&_:is(button,input)]:scroll-mb-36">
      <fieldset aria-describedby={describedBy} className={cn('grid min-w-0 grid-cols-2 gap-x-2 gap-y-1', className)}>
        <legend className="sr-only">{label}</legend>
        {children}
      </fieldset>
    </li>
  );
}
