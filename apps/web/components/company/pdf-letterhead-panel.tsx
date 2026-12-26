'use client';

import { CheckIcon } from '@solar-icons/react/linear/check';
import { GalleryIcon as ImageIcon } from '@solar-icons/react/line-duotone/gallery';
import { TrashBinTrashIcon as TrashIcon } from '@solar-icons/react/linear/trash-bin-trash';
import { UploadMinimalisticIcon as UploadSimpleIcon } from '@solar-icons/react/linear/upload-minimalistic';
import { useRef, useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/dialog';
import { FileField, FormMessage, TextAreaField } from '@/components/ui/field';
import { Panel, PanelTitle } from '@/components/ui/panel';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useToast } from '@/components/ui/toast';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { isApiError } from '@/lib/api/client';
import { companyApi, type CompanySettings } from '@/lib/api/company';
import { errorMessage } from '@/lib/api/messages';

const LOGO_MAX_BYTES = 1024 * 1024;
const FOOTER_MAX = 500;
const LOGO_TYPES = ['image/png', 'image/jpeg'];
const CONFLICT = 'مشخصات شرکت در این فاصله تغییر کرده است. وضعیت تازه بارگذاری شد؛ دوباره تلاش کنید.';

export function PdfLetterheadPanel() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const settings = useResource(`company-settings:${companyId}`, (signal) => companyApi.settings(companyId, { signal }));

  return (
    <Panel aria-labelledby="pdf-letterhead-title" className="flex flex-col gap-4">
      <PanelTitle id="pdf-letterhead-title" icon={<ImageIcon size={18} aria-hidden className="text-primary" />}>
        سربرگ شرکت
      </PanelTitle>
      {settings.data === undefined && settings.error ? (
        <ErrorState
          message={errorMessage(settings.error)}
          action={
            <Button variant="secondary" onClick={settings.reload}>
              تلاش دوباره
            </Button>
          }
        />
      ) : settings.data === undefined ? (
        <SkeletonRows rows={2} />
      ) : (
        <LetterheadEditor
          key={companyId}
          settings={settings.data}
          canEdit={can('company_settings', 'edit')}
          onSaved={settings.setData}
          onConflict={settings.reload}
        />
      )}
    </Panel>
  );
}

function LetterheadEditor({
  settings,
  canEdit,
  onSaved,
  onConflict,
}: {
  settings: CompanySettings;
  canEdit: boolean;
  onSaved: (settings: CompanySettings) => void;
  onConflict: () => void;
}) {
  const { company } = useCompany();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [editedFooter, setEditedFooter] = useState<string | null>(null);
  const footer = editedFooter ?? settings.letterhead_footer ?? '';
  const logoForm = useFormSubmit('letterhead');
  const footerForm = useFormSubmit('letterhead');
  const busy = logoForm.busy || footerForm.busy;

  async function run(
    form: ReturnType<typeof useFormSubmit>,
    action: () => Promise<CompanySettings>,
    success: string,
  ): Promise<boolean> {
    let conflicted = false;
    const saved = await form.submit(async () => {
      try {
        return await action();
      } catch (error) {
        if (isApiError(error) && error.status === 409) conflicted = true;
        throw error;
      }
    });
    if (saved) {
      toast.success(success);
      onSaved(saved);
      return true;
    }
    if (conflicted) {
      form.clearErrors();
      toast.error(CONFLICT);
      onConflict();
    }
    return false;
  }

  async function onUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return logoForm.reject({ logo: 'فایل لوگو را انتخاب کنید.' });
    if (!LOGO_TYPES.includes(file.type)) return logoForm.reject({ logo: 'لوگو باید تصویر PNG یا JPEG باشد.' });
    if (file.size > LOGO_MAX_BYTES) return logoForm.reject({ logo: 'حجم لوگو باید حداکثر ۱ مگابایت باشد.' });
    const done = await run(logoForm, () => companyApi.uploadLogo(company.company_id, settings.version, file), 'لوگوی سربرگ ذخیره شد.');
    if (done) {
      setFile(null);
      if (input.current) {
        input.current.value = '';
        input.current.dispatchEvent(new Event('change', { bubbles: true }));
      }
    }
  }

  async function onRemove() {
    setConfirmRemove(false);
    await run(logoForm, () => companyApi.removeLogo(company.company_id, settings.version), 'لوگوی سربرگ حذف شد.');
  }

  async function onSaveFooter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = footer.trim();
    if (value.length > FOOTER_MAX) {
      return footerForm.reject({ letterhead_footer: 'پاورقی حداکثر ۵۰۰ نویسه است.' });
    }
    const saved = await run(
      footerForm,
      () => companyApi.updateLetterheadFooter(company.company_id, settings.version, value || null),
      'پاورقی PDF ذخیره شد.',
    );
    if (saved) setEditedFooter(null);
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex min-h-28 items-center justify-center rounded-control border border-dashed border-border bg-surface p-4">
        {settings.has_logo ? (
          // eslint-disable-next-line @next/next/no-img-element -- authorized same-origin API image, not a static asset
          <img
            src={companyApi.logoUrl(company.company_id, settings.version)}
            alt={`لوگوی ${settings.legal_name}`}
            className="max-h-24 max-w-full object-contain"
          />
        ) : (
          <p className="text-sm text-muted">لوگویی بارگذاری نشده است.</p>
        )}
      </div>
      {canEdit ? (
        <form noValidate onSubmit={onUpload} className="flex flex-col gap-4" aria-label="بارگذاری لوگوی سربرگ">
          <FileField
            ref={input}
            id="letterhead-logo"
            label={settings.has_logo ? 'لوگوی جدید' : 'فایل لوگوی سربرگ'}
            icon={<UploadSimpleIcon size={18} />}
            accept="image/png,image/jpeg"
            hint="PNG یا JPEG، حداکثر ۱ مگابایت"
            error={logoForm.fieldErrors.logo}
            disabled={busy}
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              logoForm.clearErrors();
            }}
          />
          <FormMessage>{logoForm.formError}</FormMessage>
          <div className="flex flex-wrap justify-end gap-2">
            {settings.has_logo ? (
              <Button
                variant="secondary"
                icon={<TrashIcon size={18} aria-hidden />}
                onClick={() => setConfirmRemove(true)}
                disabled={busy}
              >
                حذف لوگو
              </Button>
            ) : null}
            <Button type="submit" busy={logoForm.busy} busyLabel="در حال بارگذاری" disabled={busy || !file} icon={<UploadSimpleIcon size={18} aria-hidden />}>
              {settings.has_logo ? 'جایگزینی لوگو' : 'بارگذاری لوگو'}
            </Button>
          </div>
        </form>
      ) : (
        <p className="text-sm text-muted">مجوز ویرایش سربرگ و پاورقی شرکت را ندارید.</p>
      )}
      {canEdit ? (
        <form onSubmit={onSaveFooter} className="flex flex-col gap-3 border-t border-border pt-4" aria-label="پاورقی PDF">
          <TextAreaField
            id="letterhead-letterhead_footer"
            label="متن پاورقی PDF"
            hint="این متن در پایین صفحه‌های PDF شرکت درج می‌شود."
            value={footer}
            maxLength={FOOTER_MAX}
            error={footerForm.fieldErrors.letterhead_footer}
            disabled={busy}
            onChange={(event) => {
              setEditedFooter(event.target.value);
              footerForm.clearErrors();
            }}
          />
          <FormMessage>{footerForm.formError}</FormMessage>
          <div className="flex justify-end">
            <Button
              type="submit"
              busy={footerForm.busy}
              busyLabel="در حال ذخیره"
              disabled={busy || footer.trim() === (settings.letterhead_footer ?? '')}
              icon={<CheckIcon size={18} aria-hidden />}
            >
              ذخیرهٔ پاورقی
            </Button>
          </div>
        </form>
      ) : (
        <div className="border-t border-border pt-4">
          <p className="text-sm font-medium">متن پاورقی PDF</p>
          <p className="whitespace-pre-wrap break-words text-sm text-muted">{footer || 'پاورقی تنظیم نشده است.'}</p>
        </div>
      )}
      <ConfirmDialog
        open={confirmRemove}
        onCancel={() => setConfirmRemove(false)}
        onConfirm={onRemove}
        title="حذف لوگوی سربرگ"
        confirmLabel="حذف لوگو"
        destructive
        description={
          <p>خروجی‌های PDF بعدی شرکت بدون لوگو ساخته می‌شوند.</p>
        }
      />
    </div>
  );
}
