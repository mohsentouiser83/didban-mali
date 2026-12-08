"use client";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input, AmountInput } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import type { ChequeController } from "@/hooks/use-cheques";
export function ChequeForm({ c }: { c: ChequeController }) {
  return (
    <Drawer
      title="ثبت چک"
      open={c.creating}
      onOpenChange={(open) => {
        if (!c.command.busy) c.setCreating(open);
      }}
    >
      <Form
        onSubmit={(event) => {
          event.preventDefault();
          c.create();
        }}
        fieldErrors={c.command.error?.fields}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id="cheque-direction" label="نوع چک" required>
            <Select
              id="cheque-direction"
              value={c.form.direction}
              disabled={c.command.busy}
              onValueChange={(direction) =>
                c.change({ direction: direction as typeof c.form.direction, received_date: "" })
              }
              options={[
                { value: "received", label: "دریافتنی" },
                { value: "issued", label: "پرداختنی" },
                { value: "guarantee_in", label: "تضمین دیگران نزد ما" },
                { value: "guarantee_out", label: "تضمین ما نزد دیگران" },
              ]}
            />
          </Field>
          <Field id="cheque-number" name="number" label="شماره برگه چک">
            <Input
              id="cheque-number"
              dir="ltr"
              required
              maxLength={100}
              value={c.form.number}
              onChange={(e) => c.change({ number: e.target.value })}
            />
          </Field>
          <Field id="cheque-sayad-id" name="sayad_id" label="شناسهٔ صیادی"
            error={c.errors["cheque-sayad-id"]}>
            <Input id="cheque-sayad-id" dir="ltr" inputMode="numeric" maxLength={16}
              value={c.form.sayad_id} onChange={(event) => c.change({ sayad_id: event.target.value })} />
          </Field>
          {(c.form.direction === "issued" || c.form.direction === "guarantee_out") &&
            c.chequebookOptions.length > 0 && (
              <Field id="cheque-chequebook" name="chequebook_id" label="دسته‌چک شرکت">
                <Select
                  id="cheque-chequebook"
                  searchable
                  placeholder="انتخاب دسته‌چک"
                  value={c.form.chequebook_id}
                  disabled={c.command.busy}
                  options={[{ value: "", label: "بدون انتخاب دسته‌چک" }, ...c.chequebookOptions]}
                  {...ENTITY_CREATE_PROPS.chequebook}
                  onValueChange={(chequebook_id) => {
                    const cb = c.chequebookOptions.find((o) => o.value === chequebook_id);
                    const bankMatch = cb ? c.treasuryBankOptions.find((o) => o.value === cb.treasury_account_id) : undefined;
                    c.change({
                      chequebook_id,
                      ...(bankMatch ? {
                        treasury_account_id: bankMatch.value,
                        ...(bankMatch.bankName && !c.form.bank_name ? { bank_name: bankMatch.bankName } : {}),
                        ...(bankMatch.accountNumber && !c.form.bank_account ? { bank_account: bankMatch.accountNumber } : {}),
                      } : {}),
                    });
                  }}
                />
              </Field>
            )}
          <Field id="cheque-party" name="party_id" label="طرف حساب" required>
            <Select
              id="cheque-party"
              searchable
              placeholder="انتخاب طرف حساب"
              value={c.form.party_id}
              disabled={c.command.busy}
              options={c.counterpartyOptions}
              onValueChange={(party_id) => c.change({ party_id })}
              {...ENTITY_CREATE_PROPS.counterparty}
            />
          </Field>
          <Field id="cheque-treasury-bank" name="treasury_account_id" label="حساب بانکی خزانه">
            <Select
              id="cheque-treasury-bank"
              searchable
              placeholder="انتخاب بانک خزانه (اختیاری)"
              value={c.form.treasury_account_id}
              disabled={c.command.busy}
              options={[{ value: "", label: "انتخاب نشده" }, ...c.treasuryBankOptions]}
              {...ENTITY_CREATE_PROPS.treasuryAccount}
              onValueChange={(treasury_account_id) => {
                const match = c.treasuryBankOptions.find((o) => o.value === treasury_account_id);
                c.change({
                  treasury_account_id,
                  ...(match?.bankName && !c.form.bank_name ? { bank_name: match.bankName } : {}),
                  ...(match?.accountNumber && !c.form.bank_account ? { bank_account: match.accountNumber } : {}),
                });
              }}
            />
          </Field>
          <Field id="cheque-bank" name="bank_name" label="بانک صادرکننده" required>
            <Input
              id="cheque-bank"
              required
              maxLength={120}
              value={c.form.bank_name}
              onChange={(e) => c.change({ bank_name: e.target.value })}
            />
          </Field>
          <Field id="cheque-branch" name="branch_name" label="نام شعبه">
            <Input
              id="cheque-branch"
              maxLength={120}
              value={c.form.branch_name}
              onChange={(e) => c.change({ branch_name: e.target.value })}
            />
          </Field>
          <Field id="cheque-issuer" name="issuer_name" label="صاحب / صادرکننده چک">
            <Input
              id="cheque-issuer"
              maxLength={150}
              value={c.form.issuer_name}
              onChange={(e) => c.change({ issuer_name: e.target.value })}
            />
          </Field>
          <Field
            id="cheque-account"
            name="bank_account"
            label={
              c.form.direction === "issued"
                ? "حساب صادرکننده شرکت"
                : "حساب صادرکننده چک"
            }
          >
            <Input
              id="cheque-account"
              dir="ltr"
              required
              maxLength={100}
              value={c.form.bank_account}
              onChange={(e) => c.change({ bank_account: e.target.value })}
            />
          </Field>
          <Field id="cheque-amount" name="amount" label="مبلغ (ریال)">
            <AmountInput
              id="cheque-amount"
              required
              value={c.form.amount}
              onValueChange={(amount) => c.change({ amount })}
            />
          </Field>
          <Field
            id="cheque-issue"
            name="issue_date"
            label="تاریخ صدور"
            error={c.errors["cheque-issue"]}
            required
          >
            <PersianDatePicker
              id="cheque-issue"
              value={c.form.issue_date}
              onChange={(issue_date) => c.change({ issue_date })}
            />
          </Field>
          {(c.form.direction === "received" || c.form.direction === "guarantee_in") && (
            <Field id="cheque-received" name="received_date" label="تاریخ دریافت">
              <PersianDatePicker id="cheque-received" value={c.form.received_date}
                onChange={(received_date) => c.change({ received_date })} />
            </Field>
          )}
          <Field
            id="cheque-due"
            name="due_date"
            label="سررسید"
            error={c.errors["cheque-due"]}
            required
          >
            <PersianDatePicker
              id="cheque-due"
              value={c.form.due_date}
              onChange={(due_date) => c.change({ due_date })}
            />
          </Field>
        </div>
        <FormMessage error>{!c.workspace.periodId ? "دوره را از هدر انتخاب کنید." : c.command.error?.message}</FormMessage>
        <Button type="submit" busy={c.command.busy}>
          ثبت اطلاعات چک
        </Button>
      </Form>
    </Drawer>
  );
}
