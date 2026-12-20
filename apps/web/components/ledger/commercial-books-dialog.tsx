'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FileField, FormMessage, TextField } from '@/components/ui/field';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useToast } from '@/components/ui/toast';
import { closeApi, type ClosePackage } from '@/lib/api/fiscal-close';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { digits } from './fiscal-close-shared';

export function CommercialBooksDialog({ row, onClose }: { row: ClosePackage; onClose: () => void }) {
  const { company: { company_id: id } } = useCompany();
  const [file, setFile] = useState<File | null>(null);
  const [start, setStart] = useState(() => journalDateInput(row.snapshot.start_date));
  const [end, setEnd] = useState(() => journalDateInput(row.snapshot.end_date));
  const form = useFormSubmit('commercial-books');
  const toast = useToast();
  async function generate() {
    const isoStart = journalDateToIso(start), isoEnd = journalDateToIso(end);
    const errors: Record<string, string> = {};
    if (!file || !file.name.toLowerCase().endsWith('.xlsx')) errors.file = 'فایل خالی قالب اکسل با پسوند ‎.xlsx را انتخاب کنید.';
    else if (!file.size || file.size > 5 * 1024 * 1024) errors.file = 'اندازه فایل باید بین صفر و ۵ مگابایت باشد.';
    if (!isoStart || isoStart < row.snapshot.start_date || isoStart > row.snapshot.end_date) errors.start_date = 'تاریخ شروع باید در محدوده بسته باشد.';
    if (!isoEnd || isoEnd < row.snapshot.start_date || isoEnd > row.snapshot.end_date || (isoStart && isoEnd < isoStart)) errors.end_date = 'تاریخ پایان معتبر در محدوده بسته وارد کنید.';
    if (Object.keys(errors).length || !file || !isoStart || !isoEnd) return form.reject(errors);
    const result = await form.submit(() => closeApi.filingWorkbook(id, row.fiscal_year, row.version, file, isoStart, isoEnd));
    if (!result) return;
    const url = URL.createObjectURL(result);
    const link = document.createElement('a');
    link.href = url;
    link.download = `commercial-books-filing-${row.fiscal_year}-v${row.version}.xlsx`;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast.success('فایل دفاتر تجاری آماده دریافت شد.');
    onClose();
  }
  return <Dialog open title="تکمیل قالب دفاتر تجاری" onClose={() => { if (!form.busy) onClose(); }} footer={<Button busy={form.busy} onClick={generate}>تکمیل و دریافت اکسل</Button>}><div className="grid gap-3"><p className="text-sm text-muted">سال مالی {digits(row.fiscal_year)} · بسته تأیید‌شده نسخه {digits(row.version)}</p><FileField id="commercial-books-file" label="قالب خالی دفاتر تجاری" required accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hint="فایل اکسل یک‌برگی با ۹ ستون مورد پذیرش گردش‌کار را انتخاب کنید." onChange={event => setFile(event.target.files?.[0] ?? null)} error={form.fieldErrors.file}/><div className="grid gap-3 sm:grid-cols-2"><TextField id="commercial-books-start_date" label="از تاریخ (شمسی)" calendar ltr value={start} onChange={event => setStart(event.target.value)} error={form.fieldErrors.start_date}/><TextField id="commercial-books-end_date" label="تا تاریخ (شمسی)" calendar ltr value={end} onChange={event => setEnd(event.target.value)} error={form.fieldErrors.end_date}/></div><p className="text-sm text-warning">فایل برای بازبینی و ارسال مجاز آماده می‌شود. پذیرش قانونی و ثبت ارسال در این گردش قابل احراز نیست.</p><FormMessage>{form.formError}</FormMessage></div></Dialog>;
}
