'use client';

import { HashIcon } from '@phosphor-icons/react/dist/csr/Hash';
import { ListBulletsIcon } from '@phosphor-icons/react/dist/csr/ListBullets';
import { TextAaIcon } from '@phosphor-icons/react/dist/csr/TextAa';
import { TreeStructureIcon } from '@phosphor-icons/react/dist/csr/TreeStructure';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { CheckboxField, SelectField } from '@/components/ui/selection';
import { useToast } from '@/components/ui/toast';
import { VersionReview } from '@/components/ui/version-review';
import { useFormSubmit, type FieldErrors } from '@/hooks/use-form-submit';
import {
  chartApi, type AccountInput, type AccountLevel, type ChartAccount, type DetailPosition,
  type DetailType, type NormalBalance,
} from '@/lib/api/chart';
import { isApiError } from '@/lib/api/client';
import { balanceLabels, detailLabels, levelLabels } from '@/lib/chart-labels';
import { latinDigits } from '@/lib/journal-format';

const levels: AccountLevel[] = ['group', 'general', 'subsidiary'];
const balanceOptions = (Object.keys(balanceLabels) as NormalBalance[])
  .map((value) => ({ value, label: balanceLabels[value] }));
const knownDetailTypes = (Object.keys(detailLabels) as DetailType[])
  .map((value) => ({ value, label: detailLabels[value] }));
const parentLevelByLevel = { general: 'group', subsidiary: 'general' } as const;
const codeLength = { group: 1, general: 3, subsidiary: 5 };
const errorFields = { 'detail1.type': 'detail1', 'detail2.type': 'detail2' };

export function ChartAccountDialog({
  companyId, accounts, account, current, onClose, onSaved, onConflict,
}: {
  companyId: string;
  accounts: ChartAccount[];
  account?: ChartAccount;
  current?: ChartAccount;
  onClose: () => void;
  onSaved: () => void;
  onConflict: () => void;
}) {
  const toast = useToast();
  const { busy, fieldErrors, formError, submit, reject, clearErrors } = useFormSubmit('chart-account', errorFields);
  const [version, setVersion] = useState(account?.version ?? 0);
  const [level, setLevel] = useState<AccountLevel>(account?.level ?? 'group');
  const [parentId, setParentId] = useState(account?.parent_id ?? '');
  const [code, setCode] = useState(account?.code ?? '');
  const [title, setTitle] = useState(account?.title ?? '');
  const [balance, setBalance] = useState<NormalBalance | ''>(account?.normal_balance ?? '');
  const [detail1, setDetail1] = useState<DetailPosition | null>(account?.detail1 ?? null);
  const [detail2, setDetail2] = useState<DetailPosition | null>(account?.detail2 ?? null);
  const [parentQuery, setParentQuery] = useState('');
  const hasNewVersion = current && current.version > version;
  const isSubsidiary = level === 'subsidiary';
  const parents = level === 'group' ? [] : accounts.filter(
    (candidate) => candidate.level === parentLevelByLevel[level]
      && (candidate.is_active || candidate.id === parentId),
  );
  const selectedParent = parents.find((parent) => parent.id === parentId);
  const normalizedQuery = parentQuery.trim().toLocaleLowerCase('fa');
  const filteredParents = parents.filter(
    (parent) => parent.id === parentId || `${parent.code} ${parent.title}`.toLocaleLowerCase('fa').includes(normalizedQuery),
  );
  const detail1Options = knownDetailTypes.filter((option) => option.value !== detail2?.type);
  const detail2Options = knownDetailTypes.filter((option) => option.value !== detail1?.type);

  function chooseLevel(nextLevel: AccountLevel) {
    setLevel(nextLevel);
    setParentId('');
    setCode('');
    setParentQuery('');
  }

  function chooseParent(id: string) {
    const parent = parents.find((candidate) => candidate.id === id);
    const suffix = selectedParent && code.startsWith(selectedParent.code)
      ? code.slice(selectedParent.code.length)
      : '';
    setParentId(id);
    setCode(parent ? `${parent.code}${suffix}` : '');
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (hasNewVersion) return;
    const errors: FieldErrors = {};
    if (level !== 'group' && !parentId) errors.parent_id = 'حساب بالادستی را انتخاب کنید.';
    if (code.length !== codeLength[level] || !/^[1-9][0-9]*$/.test(code) || code.endsWith('00')) {
      errors.code = 'کد کامل این سطح را وارد کنید.';
    } else if (selectedParent && !code.startsWith(selectedParent.code)) {
      errors.code = `کد باید با ${selectedParent.code} شروع شود.`;
    }
    if (!title.trim()) errors.title = 'عنوان حساب را وارد کنید.';
    if (isSubsidiary && !balance) errors.normal_balance = 'ماهیت حساب را انتخاب کنید.';
    if (Object.keys(errors).length) return reject(errors);
    const body: AccountInput = {
      level, code, title: title.trim(), parent_id: level === 'group' ? null : parentId,
      normal_balance: isSubsidiary && balance ? balance : null,
      detail1: isSubsidiary ? detail1 : null, detail2: isSubsidiary ? detail2 : null,
    };
    const saved = await submit(async () => {
      try {
        return await (account ? chartApi.updateAccount(companyId, { ...account, version }, body) : chartApi.createAccount(companyId, body));
      } catch (error) {
        if (isApiError(error) && error.status === 409 && error.field === 'version') onConflict();
        throw error;
      }
    });
    if (saved) {
      toast.success('حساب ذخیره شد.');
      onSaved();
    }
  }

  return (
    <Dialog open size="lg" onClose={busy ? () => undefined : onClose} title={account ? 'ویرایش حساب' : 'افزودن حساب'}>
      <form noValidate onSubmit={save} className="flex flex-col gap-4">
        <SelectField id="chart-account-level" label="سطح حساب" icon={<TreeStructureIcon size={16} />}
          required options={levels.map((value) => ({ value, label: levelLabels[value] }))}
          value={level} disabled={Boolean(account)} error={fieldErrors.level}
          data-initial-focus={!account || undefined}
          onChange={(event) => chooseLevel(event.target.value as AccountLevel)} />
        {level !== 'group' ? (
          <div className="flex flex-col gap-3">
            {parents.length > 10 && !account?.has_postings ? (
              <TextField id="chart-account-parent-search" label="جست‌وجوی حساب بالادستی"
                value={parentQuery} onChange={(event) => setParentQuery(event.target.value)} />
            ) : null}
            <SelectField id="chart-account-parent_id" label="حساب بالادستی" icon={<TreeStructureIcon size={16} />}
              required placeholder={filteredParents.length ? 'انتخاب حساب' : 'حساب بالادستی در دسترس نیست'}
              options={filteredParents.map((parent) => ({ value: parent.id, label: `${parent.code} — ${parent.title}` }))}
              value={parentId} disabled={account?.has_postings}
              error={fieldErrors.parent_id} onChange={(event) => chooseParent(event.target.value)} />
          </div>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-[minmax(0,9rem)_minmax(0,1fr)]">
          <TextField id="chart-account-code" label="کد کامل" icon={<HashIcon size={16} />} required ltr
            inputMode="numeric" maxLength={codeLength[level]} value={code} readOnly={account?.has_postings}
            error={fieldErrors.code} onChange={(event) => setCode(latinDigits(event.target.value))} />
          <TextField id="chart-account-title" label="عنوان" icon={<TextAaIcon size={16} />} required
            maxLength={200} value={title} error={fieldErrors.title} data-initial-focus={account ? true : undefined}
            onChange={(event) => setTitle(event.target.value)} />
        </div>
        {isSubsidiary ? (
          <>
            <SelectField id="chart-account-normal_balance" label="ماهیت" required icon={<ListBulletsIcon size={16} />}
              placeholder="انتخاب ماهیت" options={balanceOptions} value={balance} error={fieldErrors.normal_balance}
              onChange={(event) => setBalance(event.target.value as NormalBalance)} />
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <SelectField id="chart-account-detail1" label="تفصیلی ۱" icon={<ListBulletsIcon size={16} />}
                  options={[{ value: '', label: 'بدون تفصیلی' }, ...detail1Options]}
                  value={detail1?.type ?? ''} error={fieldErrors.detail1}
                  onChange={(event) => {
                    const type = event.target.value as DetailType | '';
                    setDetail1(type ? { type, required: detail1?.required ?? false } : null);
                    if (!type) setDetail2(null);
                  }} />
                {detail1 ? <CheckboxField id="chart-account-detail1-required" label="تفصیلی ۱ الزامی است"
                  checked={detail1.required} onChange={(event) => setDetail1({ ...detail1, required: event.target.checked })} /> : null}
              </div>
              <div>
                <SelectField id="chart-account-detail2" label="تفصیلی ۲" icon={<ListBulletsIcon size={16} />}
                  options={[{ value: '', label: 'بدون تفصیلی' }, ...detail2Options]} disabled={!detail1}
                  value={detail2?.type ?? ''} error={fieldErrors.detail2}
                  onChange={(event) => {
                    const type = event.target.value as DetailType | '';
                    setDetail2(type ? { type, required: detail2?.required ?? false } : null);
                  }} />
                {detail2 ? <CheckboxField id="chart-account-detail2-required" label="تفصیلی ۲ الزامی است"
                  checked={detail2.required} onChange={(event) => setDetail2({ ...detail2, required: event.target.checked })} /> : null}
              </div>
            </div>
          </>
        ) : null}
        {hasNewVersion ? (
          <VersionReview onAccept={() => { setVersion(current.version); clearErrors(); }}>
            <p>
              <bdi dir="ltr" className="font-mono">{current.code}</bdi> — {current.title}
              {current.normal_balance ? `، ${balanceLabels[current.normal_balance]}` : ''}
              {current.is_active ? '، فعال' : '، بایگانی'}
            </p>
            {current.detail1 ? <p>تفصیلی ۱: {detailLabels[current.detail1.type]}، {current.detail1.required ? 'الزامی' : 'اختیاری'}</p> : null}
            {current.detail2 ? <p>تفصیلی ۲: {detailLabels[current.detail2.type]}، {current.detail2.required ? 'الزامی' : 'اختیاری'}</p> : null}
          </VersionReview>
        ) : null}
        <FormMessage>{formError}</FormMessage>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={busy}>انصراف</Button>
          <Button type="submit" busy={busy} disabled={hasNewVersion} busyLabel="در حال ذخیره">ذخیره</Button>
        </div>
      </form>
    </Dialog>
  );
}
