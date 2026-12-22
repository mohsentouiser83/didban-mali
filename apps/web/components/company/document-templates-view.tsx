'use client';

import { CheckIcon } from '@phosphor-icons/react/dist/csr/Check';
import { FileTextIcon } from '@phosphor-icons/react/dist/csr/FileText';
import { PencilSimpleIcon } from '@phosphor-icons/react/dist/csr/PencilSimple';
import { TextAlignRightIcon } from '@phosphor-icons/react/dist/csr/TextAlignRight';
import { TextTIcon } from '@phosphor-icons/react/dist/csr/TextT';
import { useState, type FormEvent } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DialogPresence, Dialog } from '@/components/ui/dialog';
import { FormMessage, TextAreaField, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { RowActions } from '@/components/ui/row-actions';
import { Switch } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { TableExchange, TableToolbarScope } from '@/components/ui/table-tools';
import { useToast } from '@/components/ui/toast';
import { WorkbookExportLink } from '@/components/ui/workbook-export-link';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import { companyApi, type DocumentTemplate } from '@/lib/api/company';
import { errorMessage } from '@/lib/api/messages';

import { LetterheadLogoPanel } from './letterhead-logo-panel';

const TITLE_MAX = 80;
const FOOTER_MAX = 500;

function YesNo({ value }: { value: boolean }) {
  return value ? <Badge tone="success">نمایش</Badge> : <Badge>بدون نمایش</Badge>;
}

export function DocumentTemplatesView() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const templates = useResource(`document-templates:${companyId}`, (signal) => companyApi.templates(companyId, { signal }));
  const [editing, setEditing] = useState<DocumentTemplate | null>(null);
  const canEdit = can('company_settings', 'edit');

  return (
    <>
      <PageHeader
        icon={<FileTextIcon size={24} weight="duotone" />}
        title="سربرگ و قالب اسناد"
        description="عنوان، لوگو، هویت مالیاتی و پانویس هر نوع سند چاپی"
      />
      <LetterheadLogoPanel />
      <TableToolbarScope><Panel aria-label="قالب اسناد" className="flex flex-col gap-4">
        {can('company_settings', 'export') ? (
          <TableExchange><WorkbookExportLink companyId={companyId} kind="document-templates" /></TableExchange>
        ) : null}
        {templates.data === undefined && templates.error ? (
          <ErrorState
            message={errorMessage(templates.error)}
            action={
              <Button variant="secondary" onClick={templates.reload}>
                تلاش دوباره
              </Button>
            }
          />
        ) : templates.data === undefined ? (
          <SkeletonRows rows={2} />
        ) : (
          <Table stickyFirstColumn searchScope="all" caption="قالب چاپی هر نوع سند">
            <THead>
              <tr>
                <TH>نوع سند</TH>
                <TH>عنوان چاپی</TH>
                <TH>لوگو</TH>
                <TH>هویت مالیاتی</TH>
                <TH>پانویس</TH>
                {canEdit ? (
                  <TH className="w-px">
                    <span className="sr-only">عملیات</span>
                  </TH>
                ) : null}
              </tr>
            </THead>
            <tbody>
              {templates.data.map((row) => (
                <TR key={row.document_type}>
                  <TD className="font-medium">{row.label}</TD>
                  <TD>{row.title}</TD>
                  <TD>
                    <YesNo value={row.show_logo} />
                  </TD>
                  <TD>
                    <YesNo value={row.show_tax_identity} />
                  </TD>
                  <TD className="max-w-64 truncate text-muted" title={row.footer ?? undefined}>
                    {row.footer || 'ندارد'}
                  </TD>
                  {canEdit ? (
                    <TD className="text-end w-px whitespace-nowrap">
                      <RowActions label={`عملیات ${row.label}`} actions={[{
                        id: 'edit', label: 'ویرایش', icon: <PencilSimpleIcon size={16} />,
                        onSelect: () => setEditing(row),
                      }]} />
                    </TD>
                  ) : null}
                </TR>
              ))}
            </tbody>
          </Table>
        )}
      </Panel></TableToolbarScope>
      <DialogPresence>{editing ? (
        <EditTemplateDialog
          key={`${editing.document_type}:${editing.version}`}
          template={editing}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            templates.setData((templates.data ?? []).map((item) => (item.document_type === saved.document_type ? saved : item)));
            setEditing(null);
          }}
          onConflict={() => {
            setEditing(null);
            templates.reload();
          }}
        />
      ) : null}</DialogPresence>
    </>
  );
}

function EditTemplateDialog({
  template,
  onClose,
  onSaved,
  onConflict,
}: {
  template: DocumentTemplate;
  onClose: () => void;
  onSaved: (template: DocumentTemplate) => void;
  onConflict: () => void;
}) {
  const { company } = useCompany();
  const toast = useToast();
  const [title, setTitle] = useState(template.title);
  const [showLogo, setShowLogo] = useState(template.show_logo);
  const [showTax, setShowTax] = useState(template.show_tax_identity);
  const [footer, setFooter] = useState(template.footer ?? '');
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('template');

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors: Record<string, string> = {};
    if (!title.trim()) errors.title = 'عنوان چاپی سند را وارد کنید.';
    else if (title.trim().length > TITLE_MAX) errors.title = 'عنوان چاپی حداکثر ۸۰ نویسه است.';
    if (footer.trim().length > FOOTER_MAX) errors.footer = 'پانویس حداکثر ۵۰۰ نویسه است.';
    if (Object.keys(errors).length) return reject(errors);
    let conflicted = false;
    const saved = await submit(async () => {
      try {
        return await companyApi.updateTemplate(company.company_id, template.document_type, {
          version: template.version,
          title: title.trim(),
          show_logo: showLogo,
          show_tax_identity: showTax,
          footer: footer.trim() || null,
        });
      } catch (error) {
        if (isApiError(error) && error.status === 409 && !error.field) conflicted = true;
        throw error;
      }
    });
    if (saved) {
      toast.success(`قالب «${saved.label}» ذخیره شد.`);
      onSaved(saved);
    } else if (conflicted) {
      toast.error('این قالب در این فاصله تغییر کرده است. فهرست تازه بارگذاری شد؛ دوباره بررسی کنید.');
      onConflict();
    }
  }

  return (
    <Dialog
      open
      onClose={busy ? () => undefined : onClose}
      title={`قالب ${template.label}`}
      description="تغییر‌ها روی اسناد چاپی بعدی اثر دارد؛ نسخهٔ نهایی‌شدهٔ اسناد قبلی تغییر نمی‌کند."
      icon={<FileTextIcon size={22} weight="duotone" />}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <TextField
          id="template-title"
          label="عنوان چاپی"
          icon={<TextTIcon size={18} />}
          required
          maxLength={TITLE_MAX}
          data-initial-focus
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          error={fieldErrors.title}
        />
        <Switch id="template-show-logo" label="نمایش لوگو" checked={showLogo} onCheckedChange={setShowLogo} disabled={busy} />
        <Switch
          id="template-show-tax"
          label="نمایش هویت مالیاتی"
          description="شناسهٔ ملی و کد اقتصادی شرکت"
          checked={showTax}
          onCheckedChange={setShowTax}
          disabled={busy}
        />
        <TextAreaField
          id="template-footer"
          label="پانویس"
          icon={<TextAlignRightIcon size={18} />}
          maxLength={FOOTER_MAX}
          hint="اختیاری؛ مثلاً نشانی، تلفن یا شرایط پرداخت."
          value={footer}
          onChange={(event) => setFooter(event.target.value)}
          error={fieldErrors.footer}
        />
        <FormMessage>{formError}</FormMessage>
        <div className="flex justify-end gap-3">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            انصراف
          </Button>
          <Button type="submit" busy={busy} busyLabel="در حال ذخیره" icon={<CheckIcon size={18} aria-hidden />}>
            ذخیره
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
