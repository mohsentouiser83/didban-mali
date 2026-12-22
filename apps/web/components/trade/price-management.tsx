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
import { accessApi } from '@/lib/api/access';
import { commercialApi } from '@/lib/api/commercial';
import { masterApi, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { formatDate } from '@/lib/format';
import { journalDateInput, journalDateToIso } from '@/lib/journal-format';
import { formatOrderAmount, formatOrderQuantity, parseOrderDecimal } from '@/lib/trade-orders';

export function PriceManagementView() {
  return <PriceRulesPanel standalone />;
}

export function PriceRulesPanel({ item, standalone = false }: { item?: MasterRecord; standalone?: boolean }) {
  const { company: { company_id: id }, can } = useCompany();
  const permitted = can('sales', 'view') && can('items', 'view');
  const items = useResource(permitted && !item ? `price-items:${id}` : null, signal => masterApi.stockItems(id, signal));
  const prices = useResource(permitted ? `price-rules:${id}:${item?.id ?? 'all'}` : null,
    signal => commercialApi.prices(id, item?.id ?? '', signal));
  const branches = useResource(permitted && can('branches', 'view') ? `price-branches:${id}` : null, signal => accessApi.listBranches(id, { signal }));
  const channels = useResource(permitted && can('dimensions', 'view') ? `price-channels:${id}` : null, signal => masterApi.list(id, 'sales_channel', signal));
  const [adding, setAdding] = useState(false);
  const allowCreate = permitted && can('sales', 'create') && (!item || item.is_active);
  const itemLabel = (key: string) => {
    const record = items.data?.find(row => row.id === key);
    return record ? `${record.name} · ${record.code}` : key;
  };
  const createAction = allowCreate ? <Button onClick={() => setAdding(true)} disabled={!item && (items.loading || !!items.error)}>ثبت قیمت</Button> : null;
  const content = !permitted ? <ErrorState message="مجوز مشاهده اطلاعات کالا و فروش لازم است." /> : <section className="space-y-3" aria-label="قواعد قیمت">
    {!standalone && createAction && <div className="flex justify-end">{createAction}</div>}
    {items.loading || prices.loading ? <SkeletonRows /> : items.error ?
      <ErrorState message={errorMessage(items.error)} action={<Button variant="secondary" onClick={items.reload}>تلاش دوباره</Button>} /> : prices.error ?
      <ErrorState message={errorMessage(prices.error)} action={<Button variant="secondary" onClick={prices.reload}>تلاش دوباره</Button>} /> :
      <Table stickyFirstColumn={!item} caption="قواعد قیمت" emptyContent={<EmptyState icon={<TagIcon size={40} weight="duotone" />} title="قاعده قیمتی ثبت نشده است" />}>
        <THead><tr>{!item && <TH type="options">کالا</TH>}<TH>گروه</TH><TH>شعبه</TH><TH>کانال فروش</TH><TH>قرارداد</TH><TH>حداقل مقدار</TH><TH>قیمت واحد</TH><TH>حداقل حاشیه سود واحد</TH><TH>از تاریخ</TH><TH>تا تاریخ</TH></tr></THead>
        <tbody>{prices.data?.map(row => <TR key={row.id}>
          {!item && <TD>{itemLabel(row.item_id)}</TD>}
          <TD>{row.price_group}</TD>
          <TD>{row.branch_id ? branches.data?.find(branch => branch.id === row.branch_id)?.name ?? 'محدود' : 'همه'}</TD>
          <TD>{row.sales_channel_id ? channels.data?.find(channel => channel.id === row.sales_channel_id)?.name ?? 'محدود' : 'همه'}</TD>
          <TD>{row.contract_id ? <bdi>{row.contract_id.slice(0, 8)}</bdi> : 'عمومی'}</TD>
          <TD>{formatOrderQuantity(row.min_quantity)}</TD><TD>{formatOrderAmount(row.unit_price_irr)}</TD>
          <TD>{row.margin_floor_irr === null ? '—' : formatOrderAmount(row.margin_floor_irr)}</TD>
          <TD>{formatDate(row.valid_from)}</TD><TD>{row.valid_to ? formatDate(row.valid_to) : 'بدون پایان'}</TD>
        </TR>)}</tbody>
      </Table>}
    <DialogPresence>{adding && allowCreate && <PriceEditor item={item} items={items.data ?? []} onClose={() => setAdding(false)}
      onSaved={() => { setAdding(false); prices.reload(); }} />}</DialogPresence>
  </section>;
  return standalone ? <>
    <PageHeader icon={<TagIcon size={24} />} title="قیمت‌گذاری" actions={createAction} />
    <Panel>{content}</Panel>
  </> : content;
}

function PriceEditor({ item, items, onClose, onSaved }: { item?: MasterRecord; items: MasterRecord[]; onClose: () => void; onSaved: () => void }) {
  const { company: { company_id: id }, can, access } = useCompany();
  const [itemId, setItemId] = useState(item?.id ?? '');
  const [branch, setBranch] = useState('');
  const [channel, setChannel] = useState('');
  const [party, setParty] = useState('');
  const [contract, setContract] = useState('');
  const parties = useResource(can('counterparties', 'view') ? `price-parties:${id}` : null, signal => masterApi.list(id, 'counterparty', signal));
  const contracts = useResource(party && can('counterparties', 'view') ? `price-contracts:${id}:${party}` : null, signal => commercialApi.contracts(id, party, signal));
  const branches = useResource(can('branches', 'view') ? `price-editor-branches:${id}` : null, signal => accessApi.listBranches(id, { signal }));
  const channels = useResource(can('dimensions', 'view') ? `price-editor-channels:${id}` : null, signal => masterApi.list(id, 'sales_channel', signal));
  const [from, setFrom] = useState(journalDateInput);
  const [to, setTo] = useState('');
  const [group, setGroup] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [amount, setAmount] = useState('');
  const [floor, setFloor] = useState('');
  const { busy, fieldErrors, formError, submit, reject } = useFormSubmit('price-rule');
  async function save() {
    const valid_from = journalDateToIso(from);
    const valid_to = to ? journalDateToIso(to) : null;
    const min_quantity = parseOrderDecimal(quantity);
    const unit_price_irr = parseOrderDecimal(amount);
    const margin_floor_irr = floor ? parseOrderDecimal(floor) : null;
    if (!itemId) return reject({ item_id: 'کالا را انتخاب کنید.' });
    if (!valid_from) return reject({ valid_from: 'تاریخ شروع معتبر وارد کنید.' });
    if (to && (!valid_to || valid_to < valid_from)) return reject({ valid_to: 'تاریخ پایان اعتبار را بررسی کنید.' });
    if (!group.trim()) return reject({ price_group: 'گروه قیمت را وارد کنید.' });
    if (unit_price_irr === null) return reject({ unit_price_irr: 'مبلغ معتبر وارد کنید.' });
    if (party && !contract) return reject({ contract_id: 'قرارداد قیمت را انتخاب کنید.' });
    if (access?.branch_scope !== 'all' && !branch) return reject({ branch_id: 'شعبه را انتخاب کنید.' });
    if (!min_quantity || min_quantity === '0') return reject({ min_quantity: 'حداقل مقدار مثبت وارد کنید.' });
    if (floor && margin_floor_irr === null) return reject({ margin_floor_irr: 'مبلغ معتبر وارد کنید.' });
    const saved = await submit(() => commercialApi.createPrice(id, {
      item_id: itemId, valid_from, valid_to, price_group: group.trim(), min_quantity, unit_price_irr,
      margin_floor_irr, branch_id: branch || null, sales_channel_id: channel || null, contract_id: contract || null,
    }));
    if (saved) onSaved();
  }
  return <Dialog open title={item ? `ثبت قیمت ${item.name}` : 'ثبت قیمت'} placement="end"
    onClose={() => { if (!busy) onClose(); }} footer={<Button busy={busy} onClick={() => void save()}>ثبت قیمت</Button>}>
    <div className="space-y-3">
      {!item && <SelectField id="price-rule-item_id" label="کالا" required value={itemId} placeholder="انتخاب"
        options={items.filter(row => row.is_active).map(row => ({ value: row.id, label: `${row.name} · ${row.code}` }))}
        onChange={event => setItemId(event.target.value)} error={fieldErrors.item_id} />}
      <TextField id="price-rule-valid_from" label="اعتبار از (شمسی)" calendar required ltr value={from} onChange={event => setFrom(event.target.value)} error={fieldErrors.valid_from} />
      <TextField id="price-rule-valid_to" label="اعتبار تا (شمسی)" calendar ltr value={to} onChange={event => setTo(event.target.value)} error={fieldErrors.valid_to} />
      <TextField id="price-rule-price_group" label="گروه قیمت" required maxLength={40} value={group} onChange={event => setGroup(event.target.value)} error={fieldErrors.price_group} />
      <AmountField id="price-rule-unit_price_irr" label="قیمت واحد (ریال)" required value={amount} onValueChange={setAmount} error={fieldErrors.unit_price_irr} />
      {can('counterparties', 'view') && <>
        <SelectField id="price-rule-party" label="طرف قرارداد قیمت" value={party}
          options={[{ value: '', label: 'قیمت عمومی' }, ...(parties.data ?? []).filter(row => row.is_active).map(row => ({ value: row.id, label: row.name }))]}
          disabled={parties.loading} onChange={event => { setParty(event.target.value); setContract(''); }} />
        {parties.error && <FormMessage>{errorMessage(parties.error)}</FormMessage>}
        {party && <>
          <SelectField id="price-rule-contract_id" label="قرارداد قیمت" required value={contract} placeholder="انتخاب قرارداد" disabled={contracts.loading}
            options={(contracts.data ?? []).filter(row => row.status === 'active').map(row => ({ value: row.id, label: `${row.contract_kind} · ${row.id.slice(0, 8)}` }))}
            onChange={event => setContract(event.target.value)} error={fieldErrors.contract_id} />
          {contracts.error && <FormMessage>{errorMessage(contracts.error)}</FormMessage>}
        </>}
      </>}
      {can('branches', 'view') ? <>
        <SelectField id="price-rule-branch_id" label="شعبه" required={access?.branch_scope !== 'all'} value={branch}
          options={[{ value: '', label: 'همه شعب' }, ...(branches.data ?? []).filter(row => row.is_active && (access?.branch_scope === 'all' || access?.branch_ids.includes(row.id))).map(row => ({ value: row.id, label: row.name }))]}
          disabled={branches.loading} onChange={event => { setBranch(event.target.value); setChannel(''); }} error={fieldErrors.branch_id} />
        {branches.error && <FormMessage>{errorMessage(branches.error)}</FormMessage>}
      </> : access?.branch_scope !== 'all' && <FormMessage>برای تعیین شعبه، مجوز مشاهده شعبه‌ها لازم است.</FormMessage>}
      {can('dimensions', 'view') && <>
        <SelectField id="price-rule-sales_channel_id" label="کانال فروش" value={channel}
          options={[{ value: '', label: 'همه کانال‌ها' }, ...(channels.data ?? []).filter(row => row.is_active && (!row.branch_id || row.branch_id === branch)).map(row => ({ value: row.id, label: row.name }))]}
          disabled={channels.loading} onChange={event => setChannel(event.target.value)} error={fieldErrors.sales_channel_id} />
        {channels.error && <FormMessage>{errorMessage(channels.error)}</FormMessage>}
      </>}
      <TextField id="price-rule-min_quantity" label="حداقل مقدار" required value={quantity} onChange={event => setQuantity(event.target.value)} error={fieldErrors.min_quantity} />
      <AmountField id="price-rule-margin_floor_irr" label="حداقل حاشیه سود واحد (ریال)" value={floor} onValueChange={setFloor} error={fieldErrors.margin_floor_irr} />
      <FormMessage>{formError}</FormMessage>
    </div>
  </Dialog>;
}
