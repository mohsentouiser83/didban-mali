'use client';

import { ImageIcon } from '@phosphor-icons/react/dist/csr/Image';
import { TrashIcon } from '@phosphor-icons/react/dist/csr/Trash';
import { UploadSimpleIcon } from '@phosphor-icons/react/dist/csr/UploadSimple';
import { useRef, useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/dialog';
import { FileField, FormMessage } from '@/components/ui/field';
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
const LOGO_TYPES = ['image/png', 'image/jpeg'];
const CONFLICT = 'مشخصات شرکت در این فاصله تغییر کرده است. وضعیت تازه بارگذاری شد؛ دوباره تلاش کنید.';

/** The company letterhead logo used by printed documents whose template shows it (D24). */
export function LetterheadLogoPanel() {
  const { company, can } = useCompany();
  const companyId = company.company_id;
  const settings = useResource(`company-settings:${companyId}`, (signal) => companyApi.settings(companyId, { signal }));

  return (
    <Panel aria-labelledby="letterhead-logo-title" className="flex flex-col gap-4">
      <PanelTitle id="letterhead-logo-title" icon={<ImageIcon size={18} aria-hidden className="text-primary" />}>
        لوگوی سربرگ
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
        <LogoEditor
          settings={settings.data}
          canEdit={can('company_settings', 'edit')}
          onSaved={settings.setData}
          onConflict={settings.reload}
        />
      )}
    </Panel>
  );
}

function LogoEditor({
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
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('logo');

  async function run(action: () => Promise<CompanySettings>, success: string): Promise<boolean> {
    let conflicted = false;
    const saved = await submit(async () => {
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
      clearErrors();
      toast.error(CONFLICT);
      onConflict();
    }
    return false;
  }

  async function onUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return reject({ logo: 'فایل لوگو را انتخاب کنید.' });
    if (!LOGO_TYPES.includes(file.type)) return reject({ logo: 'لوگو باید تصویر PNG یا JPEG باشد.' });
    if (file.size > LOGO_MAX_BYTES) return reject({ logo: 'حجم لوگو باید حداکثر ۱ مگابایت باشد.' });
    const done = await run(() => companyApi.uploadLogo(company.company_id, settings.version, file), 'لوگوی سربرگ ذخیره شد.');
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
    await run(() => companyApi.removeLogo(company.company_id, settings.version), 'لوگوی سربرگ حذف شد.');
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex min-h-28 items-center justify-center rounded-control border border-dashed border-border bg-canvas p-4">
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
            id="logo-logo"
            label={settings.has_logo ? 'لوگوی جدید' : 'فایل لوگو'}
            icon={<UploadSimpleIcon size={18} />}
            accept="image/png,image/jpeg"
            hint="PNG یا JPEG، حداکثر ۱ مگابایت. اسنادی که پیش‌تر صادر شده‌اند لوگوی همان زمان را نگه می‌دارند."
            error={fieldErrors.logo}
            disabled={busy}
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              clearErrors();
            }}
          />
          <FormMessage>{formError}</FormMessage>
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
            <Button type="submit" busy={busy} busyLabel="در حال بارگذاری" disabled={!file} icon={<UploadSimpleIcon size={18} aria-hidden />}>
              {settings.has_logo ? 'جایگزینی لوگو' : 'بارگذاری لوگو'}
            </Button>
          </div>
        </form>
      ) : (
        <p className="text-sm text-muted">مجوز ویرایش سربرگ شرکت را ندارید.</p>
      )}
      <ConfirmDialog
        open={confirmRemove}
        onCancel={() => setConfirmRemove(false)}
        onConfirm={onRemove}
        title="حذف لوگوی سربرگ"
        confirmLabel="حذف لوگو"
        destructive
        description={
          <p>اسناد چاپی بعدی بدون لوگو چاپ می‌شوند. اسنادی که پیش‌تر صادر شده‌اند لوگوی خود را نگه می‌دارند.</p>
        }
      />
    </div>
  );
}
