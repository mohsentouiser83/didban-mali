'use client';

import { TagIcon } from '@phosphor-icons/react/dist/csr/Tag';
import { useState } from 'react';
import { AmountField } from '@/components/ui/amount-field';
import { Button } from '@/components/ui/button';
import { Dialog, DialogPresence } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { PageHeader } from '@/components/ui/page-header';
import { Panel } from '@/components/ui/panel';
import { SelectField } from '@/components/ui/selection';
import { EmptyState, ErrorState, SkeletonRows } from '@/components/ui/states';
import { Table, TD, TH, THead, TR } from '@/components/ui/table';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { commercialApi, type CreditLimit } from '@/lib/api/commercial';
import { masterApi, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, parseOrderDecimal } from '@/lib/trade-orders';

export function CreditManagementView() {
  const { company: { company_id: id }, can } = useCompany();
  const permitted = can('customer_credit', 'view') && can('counterparties', 'view');
  const [adding, setAdding] = useState(false);
  const parties = useResource(permitted ? `credit-parties:${id}` : null,
    signal => masterApi.list(id, 'counterparty', signal));
  const allowCreate = permitted && can('customer_credit', 'approve');

  return <>
    <PageHeader icon={<TagIcon size={24} />} title="مدیریت اعتبار مشتریان" actions={allowCreate &&
      <Button disabled={parties.loading || !!parties.error} onClick={() => setAdding(true)}>ثبت سقف اعتبار</Button>} />
    <Panel>
      {!permitted ? <ErrorState message="مجوز مشاهده سقف اعتبار را ندارید." /> : parties.loading ? <SkeletonRows /> : parties.error ?
        <ErrorState message={errorMessage(parties.error)} action={<Button variant="secondary" onClick={parties.reload}>تلاش دوباره</Button>} /> :
        <CreditLimitsPanel parties={parties.data ?? []} creation={{ adding, setAdding }} />}
    </Panel>
  </>;
}

export function CreditLimitsPanel({ party, parties, creation }: {
  party?: MasterRecord;
  parties?: MasterRecord[];
  creation?: { adding: boolean; setAdding: (value: boolean) => void };
}) {
  const { company: { company_id: id }, can } = useCompany();
  const permitted = can('customer_credit', 'view') && can('counterparties', 'view');
  const records = useResource<CreditLimit[]>(permitted ? `credit-limits:${id}:${party?.id ?? 'customers'}` : null,
    signal => commercialApi.credits(id, party?.id ?? '', signal));
  const [localAdding, setLocalAdding] = useState(false);
  const { adding, setAdding } = creation ?? { adding: localAdding, setAdding: setLocalAdding };
  const allowCreate = permitted && can('customer_credit', 'approve') && (!party || party.is_active);
  const title = 'سقف اعتبار مشتری';
  if (!permitted) return null;
  return <section className="space-y-3" aria-label={title}>
    {!creation && <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-medium">{title}</h3>
      {allowCreate && <Button onClick={() => setAdding(true)}>ثبت سقف اعتبار</Button>}
    </div>}
    {records.loading ? <SkeletonRows /> : records.error ?
      <ErrorState message={errorMessage(records.error)} action={<Button variant="secondary" onClick={records.reload}>تلاش دوباره</Button>} /> :
      <Table caption={title} emptyContent={<EmptyState icon={<TagIcon size={40} />} title="سقف اعتباری ثبت نشده است" />}>
        <THead><tr>{!party && <TH type="options">طرف حساب</TH>}<TH>سقف اعتبار</TH><TH>از تاریخ</TH><TH>تا تاریخ</TH></tr></THead>
        <tbody>{records.data?.map(row => <TR key={row.id}>
          {!party && <TD>{parties?.find(p => p.id === row.counterparty_id)?.name ?? row.counterparty_id}</TD>}
          <TD>{formatOrderAmount(row.limit_irr)}</TD><TD>{formatDate(row.valid_from)}</TD><TD>{row.valid_to ? formatDate(row.valid_to) : 'بدون پایان'}</TD>
        </TR>)}</tbody>
      </Table>}
    <DialogPresence>{adding && allowCreate && <CreditLimitEditor party={party} parties={parties} onClose={() => setAdding(false)}
      onSaved={() => { setAdding(false); records.reload(); }} />}</DialogPresence>
  </section>;
}

function CreditLimitEditor({ party, parties, onClose, onSaved }: { party?: MasterRecord; parties?: MasterRecord[]; onClose: () => void; onSaved: () => void }) {
  const { company: { company_id: id } } = useCompany();
  const [selected,setSelected]=useState(party?.id??'');
  const [amount, setAmount] = useState('');
  const [from, setFrom] = useState(journalDateInput);
  const [to, setTo] = useState('');
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('credit-limit');
  async function save() {
    const valid_from = journalDateToIso(from);
    const valid_to = to ? journalDateToIso(to) : null;
    const limit_irr = parseOrderDecimal(amount);
    if (!selected) return reject({ counterparty_id: 'طرف حساب را انتخاب کنید.' });
    if (limit_irr === null) return reject({ limit_irr: 'مبلغ معتبر وارد کنید.' });
    if (!valid_from) return reject({ valid_from: 'تاریخ شروع معتبر وارد کنید.' });
    if (to && (!valid_to || valid_to < valid_from)) return reject({ valid_to: 'تاریخ پایان اعتبار را بررسی کنید.' });
    const result = await submit(() =>
      commercialApi.createCredit(id, { counterparty_id: selected, limit_irr, valid_from, valid_to }));
    if (result) onSaved();
  }
  return <Dialog open title="ثبت سقف اعتبار مشتری"
    onClose={() => { if (!busy) onClose(); }} footer={<Button busy={busy} onClick={() => void save()}>ثبت سقف اعتبار</Button>}>
    <div className="space-y-3">
      {parties && <SelectField id="credit-limit-counterparty_id" label="طرف حساب" required placeholder="انتخاب" value={selected} options={parties.filter(row=>row.is_active).map(row=>({value:row.id,label:`${row.name} · ${row.code}`}))} onChange={event=>setSelected(event.target.value)} error={fieldErrors.counterparty_id}/>}
      <AmountField id="credit-limit-limit_irr" label="سقف اعتبار (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.limit_irr} />
      <TextField id="credit-limit-valid_from" label="اعتبار از (شمسی)" calendar required ltr value={from} onChange={event => setFrom(event.target.value)} error={fieldErrors.valid_from} />
      <TextField id="credit-limit-valid_to" label="اعتبار تا (شمسی)" calendar ltr value={to} onChange={event => setTo(event.target.value)} error={fieldErrors.valid_to} />
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
