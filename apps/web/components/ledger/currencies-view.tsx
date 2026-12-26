'use client';

import { DollarMinimalisticIcon as CurrencyCircleDollarIcon } from '@solar-icons/react/line-duotone/dollar-minimalistic';
import { HashtagIcon as HashIcon } from '@solar-icons/react/linear/hashtag';
import { PenIcon as PencilSimpleIcon } from '@solar-icons/react/linear/pen';
import { AddIcon as PlusIcon } from '@solar-icons/react/linear/add';
import { TextFormatIcon as TextAaIcon } from '@solar-icons/react/line-duotone/text-format';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { VersionReview } from '@/components/ui/version-review';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import { masterApi, type Currency } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';

export function CurrenciesView({ companyId, canEdit }: { companyId: string; canEdit: boolean }) {
  const { can } = useCompany();
  const currencies = useResource(`currencies:${companyId}`, (signal) => masterApi.currencies(companyId, signal));
  const [editor, setEditor] = useState<{ currency?: Currency } | null>(null);

  return (
    <>
      <PageHeader
        icon={<CurrencyCircleDollarIcon size={24} />}
        title="ارز‌ها و منابع نرخ"
        actions={canEdit ? (
          <Button icon={<PlusIcon size={18} aria-hidden />} onClick={() => setEditor({})}>افزودن ارز</Button>
        ) : null}
      />
      <TableToolbarScope><Panel aria-label="ارز‌ها و منابع نرخ" className="flex flex-col gap-4">
        {can('company_settings', 'export') ? (
          <TableExchange><WorkbookExportLink companyId={companyId} kind="currencies" /></TableExchange>
        ) : null}
        {currencies.error ? <ErrorState message={errorMessage(currencies.error)} /> : null}
        {!currencies.data ? (
          currencies.loading ? <SkeletonRows rows={4} /> : null
        ) : (
          <Table stickyFirstColumn searchScope="all" caption="ارز‌های شرکت و منابع پیش‌فرض نرخ">
            <THead>
              <tr>
                <TH>کد</TH>
                <TH>نام ارز</TH>
                <TH>منبع پیش‌فرض نرخ</TH>
                {canEdit ? <TH className="w-px"><span className="sr-only">عملیات ردیف</span></TH> : null}
              </tr>
            </THead>
            <tbody>
              {currencies.data.map((currency) => (
                <TR key={currency.code}>
                  <TD><bdi dir="ltr" className="font-mono">{currency.code}</bdi></TD>
                  <TD className="min-w-32 font-medium">{currency.name}</TD>
                  <TD>{currency.default_rate_source ?? 'ارز مبنا'}</TD>
                  {canEdit ? (
                    <TD className="text-end w-px whitespace-nowrap">
                      {currency.version > 0 ? (
                        <RowActions label={`عملیات ${currency.name}`} actions={[{
                          id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
                          onSelect: () => setEditor({ currency }),
                        }]} />
                      ) : null}
                    </TD>
                  ) : null}
                </TR>
              ))}
            </tbody>
          </Table>
        )}
      </Panel></TableToolbarScope>
      <DialogPresence>{editor ? (
        <CurrencyDialog
          companyId={companyId}
          currency={editor.currency}
          current={currencies.data?.find((currency) => currency.code === editor.currency?.code)}
          onClose={() => setEditor(null)}
          onSaved={() => { currencies.reload(); setEditor(null); }}
          onConflict={currencies.reload}
        />
      ) : null}</DialogPresence>
    </>
  );
}

function CurrencyDialog({
  companyId, currency, current, onClose, onSaved, onConflict,
}: {
  companyId: string;
  currency?: Currency;
  current?: Currency;
  onClose: () => void;
  onSaved: () => void;
  onConflict: () => void;
}) {
  const toast = useToast();
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('currency');
  const [version, setVersion] = useState(currency?.version ?? 0);
  const [code, setCode] = useState(currency?.code ?? '');
  const [name, setName] = useState(currency?.name ?? '');
  const [source, setSource] = useState(currency?.default_rate_source ?? '');
  const hasNewVersion = current && current.version > version;

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (hasNewVersion) return;
    const errors: FieldErrors = {};
    if (!/^[A-Z]{3}$/.test(code)) errors.code = 'کد سه‌حرفی ارز را وارد کنید.';
    if (!name.trim()) errors.name = 'نام ارز را وارد کنید.';
    if (!source.trim()) errors.default_rate_source = 'منبع پیش‌فرض نرخ را وارد کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const saved = await submit(async () => {
      try {
        return await masterApi.setCurrency(companyId, code, {
          name: name.trim(), default_rate_source: source.trim(), version,
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409) onConflict();
        throw error;
      }
    });
    if (saved) {
      toast.success('تنظیمات ارز ذخیره شد.');
      onSaved();
    }
  }

  return (
    <Dialog open onClose={busy ? () => undefined : onClose} title={currency ? 'ویرایش ارز' : 'افزودن ارز'}>
      <form noValidate onSubmit={save} className="flex flex-col gap-4">
        <TextField id="currency-code" label="کد ارز" icon={<HashIcon size={16} />} required ltr
          maxLength={3} readOnly={Boolean(currency)} value={code} error={fieldErrors.code}
          onChange={(event) => setCode(event.target.value.toUpperCase())} data-initial-focus={!currency || undefined} />
        <TextField id="currency-name" label="نام ارز" icon={<TextAaIcon size={16} />} required
          maxLength={100} value={name} error={fieldErrors.name} data-initial-focus={currency ? true : undefined}
          onChange={(event) => setName(event.target.value)} />
        <TextField id="currency-default_rate_source" label="منبع پیش‌فرض نرخ"
          icon={<CurrencyCircleDollarIcon size={16} />} required maxLength={120} value={source}
          error={fieldErrors.default_rate_source} onChange={(event) => setSource(event.target.value)} />
        {hasNewVersion ? (
          <VersionReview onAccept={() => { setVersion(current.version); clearErrors(); }}>
            <p>{current.name}، منبع پیش‌فرض نرخ: {current.default_rate_source}</p>
          </VersionReview>
        ) : null}
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="cancel" onClick={onClose} disabled={busy}>انصراف</Button>
          <Button type="submit" busy={busy} disabled={hasNewVersion} busyLabel="در حال ذخیره">ذخیره</Button>
        </div>
      </form>
    </Dialog>
  );
}
