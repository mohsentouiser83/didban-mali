'use client';

import { useState } from 'react';
import { CreditLimitsPanel } from '@/components/trade/credit-management';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { FormMessage, TextField } from '@/components/ui/field';
import { SelectField } from '@/components/ui/selection';
import { ErrorState, SkeletonRows } from '@/components/ui/states';
import { useCompany } from '@/components/workspace/company-access-provider';
import { useFormSubmit } from '@/hooks/use-form-submit';
import { useResource } from '@/hooks/use-resource';
import { masterApi, type CounterpartyCommercialProfile, type MasterRecord } from '@/lib/api/master-data';
import { errorMessage } from '@/lib/api/messages';
import { toPersianDigits } from '@/lib/format';

export function CounterpartyProfileDialog({record,canEdit,onClose}:{record:MasterRecord;canEdit:boolean;onClose:()=>void}){
  return <Dialog open placement="end" title={`مشخصات تجاری ${record.name}`} onClose={onClose}>
    <CounterpartyProfilePanel record={record} canEdit={canEdit}/>
  </Dialog>;
}

export function CounterpartyProfilePanel({record,canEdit}:{record:MasterRecord;canEdit:boolean}){
  const {company:{company_id:id},can}=useCompany();
  const profile=useResource(`counterparty-commercial:${id}:${record.id}`,(signal)=>masterApi.counterpartyProfile(id,record.id,signal));
  return <>
    {profile.loading?<SkeletonRows/>:profile.error?<ErrorState message={errorMessage(profile.error)} action={<Button onClick={profile.reload}>تلاش مجدد</Button>}/>:profile.data?<ProfileEditor key={profile.data.version} profile={profile.data} recordId={record.id} canEdit={canEdit} onSaved={profile.setData}/>:null}
    {can('customer_credit','view') && profile.data && profile.data.role !== 'supplier' && <div className="mt-5 border-t border-border pt-4"><CreditLimitsPanel party={record}/></div>}
  </>;
}
function ProfileEditor({profile,recordId,canEdit,onSaved}:{profile:CounterpartyCommercialProfile;recordId:string;canEdit:boolean;onSaved:(profile:CounterpartyCommercialProfile)=>void}){
  const {company:{company_id:id}}=useCompany();
  const [role,setRole]=useState(profile.role);
  const [details,setDetails]=useState(profile.details);
  const {busy,formError,fieldErrors,submit,reject}=useFormSubmit('commercial-profile');
  const disabled=!canEdit||busy;
  async function save(){
    const invalidContact=details.contacts.findIndex((contact)=>!contact.name.trim());
    if(invalidContact>=0)return reject({[`details.contacts.${invalidContact}.name`]:'نام مخاطب را وارد کنید.'});
    const invalidAddress=details.addresses.findIndex((address)=>!address.label.trim()||!address.address.trim());
    if(invalidAddress>=0)return reject({[`details.addresses.${invalidAddress}.address`]:'عنوان و نشانی را وارد کنید.'});
    const saved=await submit(()=>masterApi.saveCounterpartyProfile(id,recordId,{version:profile.version,role,details}));
    if(saved)onSaved(saved);
  }
  return <div className="space-y-4">
    <SelectField id="commercial-profile-role" label="نقش طرف حساب" value={role} options={[{value:'customer',label:'مشتری'},{value:'supplier',label:'تأمین‌کننده'},{value:'both',label:'مشتری و تأمین‌کننده'}]} disabled={disabled} onChange={(e)=>setRole(e.target.value as typeof role)}/>
    <SelectField id="commercial-profile-classification" label="دسته‌بندی طرف حساب" value={details.classification ?? ''} disabled={disabled}
      options={[{ value: '', label: 'بدون دسته‌بندی' }, { value: 'employee', label: 'کارمند' }, { value: 'other', label: 'سایر' }]}
      error={fieldErrors['details.classification']}
      onChange={event => {
        const value = event.target.value;
        setDetails({ ...details, classification: value === 'employee' || value === 'other' ? value : null });
      }}/>
    <TextField id="commercial-profile-details.price_group" label="گروه قیمت" value={details.price_group} disabled={disabled} onChange={(e)=>setDetails({...details,price_group:e.target.value})}/>
    <TextField id="commercial-profile-details.payment_terms" label="شرایط پرداخت" value={details.payment_terms} disabled={disabled} onChange={(e)=>setDetails({...details,payment_terms:e.target.value})}/>
    <TextField id="commercial-profile-details.guarantee_evidence" label="شرح و مرجع تضمین" value={details.guarantee_evidence} disabled={disabled} onChange={(e)=>setDetails({...details,guarantee_evidence:e.target.value})}/>
    <section className="space-y-3" aria-label="اطلاعات تماس"><div className="flex items-center justify-between"><h3 className="font-medium">اطلاعات تماس</h3>{canEdit?<Button variant="secondary" disabled={disabled||details.contacts.length>=20} onClick={()=>setDetails({...details,contacts:[...details.contacts,{name:'',phone:'',email:''}]})}>افزودن اطلاعات تماس</Button>:null}</div>
      {details.contacts.length===0?<p className="text-sm text-muted">اطلاعات تماسی ثبت نشده است.</p>:null}
      {details.contacts.map((contact,index)=><div key={index} className="grid gap-2 rounded-control border border-border p-3 sm:grid-cols-2">
        <TextField id={`commercial-profile-details.contacts.${index}.name`} label={`نام مخاطب ${toPersianDigits(String(index+1))}`} required value={contact.name} disabled={disabled} error={fieldErrors[`details.contacts.${index}.name`]} onChange={(e)=>setDetails({...details,contacts:details.contacts.map((row,i)=>i===index?{...row,name:e.target.value}:row)})}/>
        <TextField id={`commercial-profile-details.contacts.${index}.phone`} label="تلفن" ltr value={contact.phone} disabled={disabled} onChange={(e)=>setDetails({...details,contacts:details.contacts.map((row,i)=>i===index?{...row,phone:e.target.value}:row)})}/>
        <TextField id={`commercial-profile-details.contacts.${index}.email`} label="ایمیل" ltr value={contact.email} disabled={disabled} onChange={(e)=>setDetails({...details,contacts:details.contacts.map((row,i)=>i===index?{...row,email:e.target.value}:row)})}/>
        {canEdit?<Button className="self-end" variant="secondary" disabled={disabled} onClick={()=>setDetails({...details,contacts:details.contacts.filter((_,i)=>i!==index)})}>حذف اطلاعات تماس</Button>:null}
      </div>)}
    </section>
    <section className="space-y-3" aria-label="نشانی‌ها"><div className="flex items-center justify-between"><h3 className="font-medium">نشانی‌ها</h3>{canEdit?<Button variant="secondary" disabled={disabled||details.addresses.length>=20} onClick={()=>setDetails({...details,addresses:[...details.addresses,{label:'',address:''}]})}>افزودن نشانی</Button>:null}</div>
      {details.addresses.length===0?<p className="text-sm text-muted">نشانی‌ای ثبت نشده است.</p>:null}
      {details.addresses.map((address,index)=><div key={index} className="space-y-2 rounded-control border border-border p-3">
        <TextField id={`commercial-profile-details.addresses.${index}.label`} label="عنوان نشانی" required value={address.label} disabled={disabled} onChange={(e)=>setDetails({...details,addresses:details.addresses.map((row,i)=>i===index?{...row,label:e.target.value}:row)})}/>
        <TextField id={`commercial-profile-details.addresses.${index}.address`} label="نشانی" required value={address.address} disabled={disabled} error={fieldErrors[`details.addresses.${index}.address`]} onChange={(e)=>setDetails({...details,addresses:details.addresses.map((row,i)=>i===index?{...row,address:e.target.value}:row)})}/>
        {canEdit?<Button variant="secondary" disabled={disabled} onClick={()=>setDetails({...details,addresses:details.addresses.filter((_,i)=>i!==index)})}>حذف نشانی</Button>:null}
      </div>)}
    </section>
    <FormMessage>{formError}</FormMessage>
    {canEdit?<Button busy={busy} onClick={()=>void save()}>ذخیره مشخصات تجاری</Button>:null}
  </div>;
}
