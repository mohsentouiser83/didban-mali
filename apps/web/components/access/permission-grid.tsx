'use client';

import { CheckCircleIcon } from '@phosphor-icons/react/dist/csr/CheckCircle';
import { MinusCircleIcon } from '@phosphor-icons/react/dist/csr/MinusCircle';

import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { ACTION_ORDER, actionLabel, moduleLabel } from '@/lib/access-labels';
import type { PermissionEntry } from '@/lib/api/types';
import { cn } from '@/lib/cn';

// Independent financial authorities, shown together so none is granted by
// accident through another permission.
export const FINANCIAL_AUTHORITIES: readonly (readonly [string, string])[] = [
  ['journals', 'post'],
  ['reports', 'approve'],
  ['reconciliation', 'approve'],
  ['payroll', 'view'],
];

export function sourceLabel(entry: PermissionEntry): string {
  return entry.profile_names.length ? entry.profile_names.join('، ') : 'بدون مجوز';
}

export function PermissionCell({ entry }: { entry: PermissionEntry }) {
  const Icon = entry.effective ? CheckCircleIcon : MinusCircleIcon;
  return (
    <div className={cn('flex min-w-24 items-start gap-1 text-xs', entry.effective ? 'text-success' : 'text-muted')}>
      <Icon aria-hidden size={16} weight="duotone" className="shrink-0" />
      <div>
        <span className="block">{entry.effective ? 'مجاز' : 'غیرمجاز'}</span>
        <span className="text-muted">{sourceLabel(entry)}</span>
      </div>
    </div>
  );
}

export function PermissionGrid({ entries, actions: toolbarActions }: { entries: PermissionEntry[]; actions?: React.ReactNode }) {
  const modules = [...new Set(entries.map((entry) => entry.module))];
  const byKey = new Map(entries.map((entry) => [`${entry.module}.${entry.action}`, entry]));
  const actions = ACTION_ORDER.filter((action) => entries.some((entry) => entry.action === action));

  return (
    <Table stickyFirstColumn interactive={false} actions={toolbarActions} caption="مجوز مؤثر هر موجودیت و عملیات و منبع آن">
      <THead>
        <tr>
          <TH>موجودیت</TH>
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
                    <PermissionCell entry={entry} />
                  ) : (
                    <span className="text-xs text-muted">
                      <span aria-hidden>—</span>
                      <span className="sr-only">این عملیات برای این موجودیت وجود ندارد</span>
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
