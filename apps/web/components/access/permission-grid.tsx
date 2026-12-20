'use client';

import { CheckCircleIcon } from '@phosphor-icons/react/dist/csr/CheckCircle';
import { MinusCircleIcon } from '@phosphor-icons/react/dist/csr/MinusCircle';

import { CompactSelect } from '@/components/ui/selection';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { ACTION_ORDER, actionLabel, moduleLabel, permissionLabel } from '@/lib/access-labels';
import type { OverrideEffect, PermissionEntry } from '@/lib/api/types';
import { cn } from '@/lib/cn';

export type OverrideChoice = OverrideEffect | 'inherit';

// Independent financial authorities, shown together so none is granted by
// accident through another permission.
export const FINANCIAL_AUTHORITIES: readonly (readonly [string, string])[] = [
  ['journals', 'post'],
  ['reports', 'approve'],
  ['reconciliation', 'approve'],
  ['payroll', 'view'],
];

export function sourceLabel(entry: PermissionEntry): string {
  if (entry.override === 'allow') return 'اجازهٔ فردی';
  if (entry.override === 'deny') return 'منع فردی';
  return 'از نقش';
}

function choices(entry: PermissionEntry) {
  return [
    { value: 'inherit', label: `پیش‌فرض نقش (${entry.role_default ? 'مجاز' : 'غیرمجاز'})` },
    { value: 'allow', label: 'اجازهٔ فردی' },
    { value: 'deny', label: 'منع فردی' },
  ];
}

export function PermissionCell({
  entry,
  disabled,
  pending,
  onChange,
}: {
  entry: PermissionEntry;
  disabled: boolean;
  pending: boolean;
  onChange: (entry: PermissionEntry, choice: OverrideChoice) => void;
}) {
  const Icon = entry.effective ? CheckCircleIcon : MinusCircleIcon;
  return (
    <div className={cn('flex min-w-36 flex-col gap-1', pending && 'opacity-60')} aria-busy={pending || undefined}>
      <span className={cn('flex items-center gap-1 text-xs', entry.effective ? 'text-success' : 'text-muted')}>
        <Icon aria-hidden size={16} weight="duotone" />
        <span>{entry.effective ? 'مجاز' : 'غیرمجاز'}</span>
        <span className="text-muted">· {sourceLabel(entry)}</span>
      </span>
      <CompactSelect
        label={`${permissionLabel(entry.module, entry.action)}: ${entry.effective ? 'مجاز' : 'غیرمجاز'}، ${sourceLabel(entry)}`}
        disabled={disabled || pending}
        value={entry.override ?? 'inherit'}
        onChange={(event) => onChange(entry, event.target.value as OverrideChoice)}
        options={choices(entry)}
      />
    </div>
  );
}

export function PermissionGrid({
  entries,
  disabled,
  pendingKey,
  onChange,
}: {
  entries: PermissionEntry[];
  disabled: boolean;
  pendingKey: string | null;
  onChange: (entry: PermissionEntry, choice: OverrideChoice) => void;
}) {
  const modules = [...new Set(entries.map((entry) => entry.module))];
  const byKey = new Map(entries.map((entry) => [`${entry.module}.${entry.action}`, entry]));
  const actions = ACTION_ORDER.filter((action) => entries.some((entry) => entry.action === action));

  return (
    <Table stickyFirstColumn caption="مجوز مؤثر هر ماژول و عملیات و منبع آن">
      <THead>
        <tr>
          <TH>ماژول</TH>
          {actions.map((action) => (
            <TH key={action}>{actionLabel(action)}</TH>
          ))}
        </tr>
      </THead>
      <tbody>
        {modules.map((module) => (
          <TR key={module}>
            <th scope="row" className="whitespace-nowrap px-3 py-2.5 text-start font-medium">
              {moduleLabel(module)}
            </th>
            {actions.map((action) => {
              const entry = byKey.get(`${module}.${action}`);
              return (
                <TD key={action}>
                  {entry ? (
                    <PermissionCell
                      entry={entry}
                      disabled={disabled}
                      pending={pendingKey === `${module}.${action}`}
                      onChange={onChange}
                    />
                  ) : (
                    <span className="text-xs text-muted">
                      <span aria-hidden>—</span>
                      <span className="sr-only">این عملیات برای این ماژول وجود ندارد</span>
                    </span>
                  )}
                </TD>
              );
            })}
          </TR>
        ))}
      </tbody>
    </Table>
  );
}
