'use client';

import { ArrowRightIcon } from '@solar-icons/react/linear/arrow-right';
import { LetterIcon as EnvelopeSimpleIcon } from '@solar-icons/react/line-duotone/letter';
import { LockKeyholeIcon as LockKeyIcon } from '@solar-icons/react/line-duotone/lock-keyhole';
import { UserRoundedIcon as UserIcon } from '@solar-icons/react/line-duotone/user-rounded';
import { UserPlusRoundedIcon as UserPlusIcon } from '@solar-icons/react/line-duotone/user-plus-rounded';
import { UsersGroupTwoRoundedIcon as UsersIcon } from '@solar-icons/react/line-duotone/users-group-two-rounded';
import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { CheckboxField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { TableDownloadLinks } from '@/components/ui/workbook-export-link';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { accessApi } from '@/lib/api/access';
import { errorMessage } from '@/lib/api/messages';
import type { User } from '@/lib/api/types';

// Installation users (administrators only). Company access is granted
// separately through each company's members page.
export function UsersView() {
  const users = useResource('users', (signal) => accessApi.listUsers({ signal }));
  const [creating, setCreating] = useState(false);

  return (
    <>
      <PageHeader
        icon={<UsersIcon size={24} />}
        title="مدیریت نصب"
        description="حساب‌های ورود این نصب. دسترسی به هر شرکت جداگانه در صفحهٔ اعضای آن شرکت تعیین می‌شود."
        actions={
          <>
            <Link
              href="/"
              className="inline-flex min-h-11 items-center gap-2 rounded-control border border-border bg-surface px-4 text-sm font-medium motion-safe:transition-colors motion-control hover:border-accent hover:bg-accent-soft"
            >
              <ArrowRightIcon aria-hidden size={16} />
              شرکت‌ها
            </Link>
            <Button icon={<UserPlusIcon size={18} aria-hidden />} onClick={() => setCreating(true)}>
              کاربر جدید
            </Button>
          </>
        }
      />
      <TableToolbarScope><Panel aria-label="کاربران نصب" className="flex flex-col gap-4">
        {users.data !== undefined ? (
          <TableExchange><TableDownloadLinks path="/api/users/export" /></TableExchange>
        ) : null}
        {users.data === undefined && users.loading ? (
          <SkeletonRows rows={3} />
        ) : users.data === undefined ? (
          <ErrorState
            message={errorMessage(users.error)}
            action={
              <Button variant="secondary" onClick={users.reload}>
                تلاش دوباره
              </Button>
            }
          />
        ) : (
          <Table stickyFirstColumn searchScope="all" caption="کاربران این نصب">
            <THead>
              <tr>
                <TH>نام</TH>
                <TH>ایمیل</TH>
                <TH>سطح</TH>
              </tr>
            </THead>
            <tbody>
              {users.data.map((user) => (
                <TR key={user.user_id}>
                  <TD className="font-medium">{user.display_name}</TD>
                  <TD>
                    <span dir="ltr">{user.email}</span>
                  </TD>
                  <TD>{user.is_installation_admin ? <Badge tone="primary">مدیر نصب</Badge> : <Badge>کاربر</Badge>}</TD>
                </TR>
              ))}
            </tbody>
          </Table>
        )}
      </Panel></TableToolbarScope>
      <CreateUserDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(user) => users.setData([...(users.data ?? []), user])}
      />
    </>
  );
}

function CreateUserDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (user: User) => void }) {
  const toast = useToast();
  const empty = { display_name: '', email: '', passphrase: '', is_installation_admin: false };
  const [values, setValues] = useState(empty);
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('user');

  function close() {
    if (busy) return;
    clearErrors();
    onClose();
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: Record<string, string> = {};
    if (!values.display_name.trim()) errors.display_name = 'نام کاربر را وارد کنید.';
    if (!values.email.trim()) errors.email = 'ایمیل را وارد کنید.';
    if (values.passphrase.length < 12) errors.passphrase = 'عبارت عبور باید دستکم ۱۲ نویسه باشد.';
    if (Object.keys(errors).length) return reject(errors);
    const user = await submit(() =>
      accessApi.createUser({ ...values, display_name: values.display_name.trim(), email: values.email.trim() }),
    );
    if (!user) return;
    toast.success(`کاربر «${user.display_name}» ساخته شد. عبارت عبور را از راهی امن به او بدهید.`);
    onCreated(user);
    setValues(empty);
    onClose();
  }

  return (
    <Dialog open={open} onClose={close} title="ساخت کاربر" icon={<UserPlusIcon size={22} />}>
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <TextField
          id="user-display_name"
          label="نام"
          icon={<UserIcon size={18} />}
          required
          data-initial-focus
          maxLength={120}
          value={values.display_name}
          onChange={(event) => setValues({ ...values, display_name: event.target.value })}
          error={fieldErrors.display_name}
        />
        <TextField
          id="user-email"
          label="ایمیل"
          type="email"
          icon={<EnvelopeSimpleIcon size={18} />}
          required
          ltr
          autoComplete="off"
          value={values.email}
          onChange={(event) => setValues({ ...values, email: event.target.value })}
          error={fieldErrors.email}
        />
        <TextField
          id="user-passphrase"
          label="عبارت عبور اولیه"
          type="password"
          icon={<LockKeyIcon size={18} />}
          required
          ltr
          autoComplete="new-password"
          hint="دستکم ۱۲ نویسه."
          value={values.passphrase}
          onChange={(event) => setValues({ ...values, passphrase: event.target.value })}
          error={fieldErrors.passphrase}
        />
        <CheckboxField
          id="user-is_installation_admin"
          label="مدیر نصب (دسترسی مدیریتی به همهٔ شرکت‌ها)"
          checked={values.is_installation_admin}
          onChange={(event) => setValues({ ...values, is_installation_admin: event.target.checked })}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
          <Button variant="cancel" onClick={close} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" busy={busy} busyLabel="در حال ساخت">
            ساخت کاربر
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
