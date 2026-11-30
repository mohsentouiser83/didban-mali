"use client";
import {Drawer} from "@/components/ui/drawer";
import {EditableRowList} from "@/components/ui/editable-row-list";
import {Button,ButtonLink} from "@/components/ui/button";
import {Field,FormMessage} from "@/components/ui/field";
import {Input} from "@/components/ui/input";
import {Select} from "@/components/ui/select";
import {Form} from "@/components/ui/form";
import {StatusMessage} from "@/components/ui/content-states";
import {useBotExtraction} from "@/hooks/use-bot-intakes";
import {persian} from "@/lib/utils";
export function BotExtractionReview({view}:{view:ReturnType<typeof useBotExtraction>}){return <Drawer title="بازبینی مدرک" open={!!view.selected} onOpenChange={open=>{if(!open&&!view.command.busy)view.close();}} className="sm:max-w-2xl">{view.proposal&&<Form onSubmit={event=>{event.preventDefault();view.save();}}>{view.unresolved&&<StatusMessage>{view.unresolved}</StatusMessage>}{view.originalLink&&<ButtonLink download href={view.originalLink} variant="secondary">دریافت اصل سند برای تطبیق</ButtonLink>}{view.proposal.proposal.text&&<p className="whitespace-pre-wrap rounded-control bg-canvas p-4">{view.proposal.proposal.text}</p>}

<Field id="media-review-family" label="نوع اطلاعات"><Select id="media-review-family" value={view.form.family} onValueChange={family=>view.change({family})} options={[{value:"unknown",label:"نیازمند تعیین نوع"},{value:"sales",label:"فاکتور فروش"},{value:"purchases",label:"فاکتور خرید"},{value:"bank",label:"گردش بانک"}]}/></Field>
<div className="grid gap-4 sm:grid-cols-2"><Field id="media-review-unit" label="واحد مبلغ"><Select id="media-review-unit" value={view.form.unit} onValueChange={unit=>view.change({unit})} options={[{value:"unknown",label:"نامعلوم؛ پرسیده شود"},{value:"IRR",label:"ریال"},{value:"TOMAN",label:"تومان"}]}/></Field><Field id="media-review-calendar" label="تقویم تاریخ"><Select id="media-review-calendar" value={view.form.calendar} onValueChange={calendar=>view.change({calendar})} options={[{value:"unknown",label:"نامعلوم؛ پرسیده شود"},{value:"jalali",label:"شمسی"},{value:"gregorian",label:"میلادی"}]}/></Field></div>
<EditableRowList title="ردیف‌های استخراج‌شده" items={view.form.rows} addDisabled={view.form.rows.length>=100} onAdd={view.add} onRemove={(_,index)=>view.remove(index)} rowClassName="p-4" renderRow={(row,index)=>(<div className="space-y-3">{([['date','تاریخ مطابق اصل سند'],['reference','شماره یا مرجع'],['party_id','طرف حساب'],['account','حساب بانک'],['amount','مبلغ مطابق اصل سند']] as const).map(([field,label])=><Field key={field} id={`media-${index}-${field}`} label={field==="amount"?view.amountLabel:label}><Input id={`media-${index}-${field}`} value={row[field]||""} maxLength={200} onChange={event=>view.line(index,field,event.target.value)}/></Field>)}</div>)}/><FormMessage error>{view.command.error?.message}</FormMessage><Button type="submit" disabled={!view.form.period_id||!view.form.rows.length} busy={view.command.busy}>ذخیره بازبینی و ادامه پردازش</Button></Form>}</Drawer>}
