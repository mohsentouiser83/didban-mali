"use client";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { SearchSelect } from "@/components/ui/search-select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import {
  LoadingState,
  ErrorState,
  EmptyState,
} from "@/components/ui/content-states";
import { CursorPagination } from "@/components/ui/pagination";
import {
  chequeActionLabels,
  chequeStateLabels,
  chequeSayadStatusLabels,
  type ChequeController,
} from "@/hooks/use-cheques";
import { displayDate } from "@/lib/utils";
export function ChequeEvents({ c }: { c: ChequeController }) {
  return (
    <Drawer
      title={c.selected ? `چک ${c.selected.number}` : "سابقه چک"}
      open={!!c.selected}
      onOpenChange={(open) => {
        if (!open && !c.command.busy) c.setSelected(null);
      }}
    >
      <div className="space-y-5">
        {c.selected && (
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <div><dt className="text-muted">وضعیت چک</dt><dd>{chequeStateLabels[c.selected.state] || "نامشخص"}</dd></div>
            <div><dt className="text-muted">وضعیت صیاد</dt><dd>{c.selected.sayad_id
              ? chequeSayadStatusLabels[c.selected.sayad_status || "not_verified"] || "نامشخص"
              : "شناسه ثبت نشده"}</dd></div>
          </dl>
        )}
        {c.workspace.canWrite && c.actionOptions.length > 0 && (
          <Form
            onSubmit={(event) => {
              event.preventDefault();
              c.apply();
            }}
            fieldErrors={c.command.error?.fields}
          >
            <Field id="cheque-action" label="رویداد" required>
              <Select
                id="cheque-action"
                value={c.action}
                onValueChange={c.setAction}
                options={c.actionOptions}
              />
            </Field>

            <Field
              id="cheque-event-date"
              name="event_date"
              label="تاریخ رویداد"
              error={c.errors["cheque-event-date"]}
              required
            >
              <PersianDatePicker
                id="cheque-event-date"
                value={c.eventDate}
                onChange={c.setEventDate}
              />
            </Field>
            {c.action === "clear" && (
              <Field
                id="cheque-event-bank"
                name="bank_id"
                label="گردش واقعی بانک"
                error={c.errors["cheque-event-bank"]}
                required
              >
                <SearchSelect
                  id="cheque-event-bank"
                  value={c.bankId}
                  selectedLabel={c.bankLabel}
                  query={c.query}
                  onQueryChange={c.setQuery}
                  onValueChange={c.selectBank}
                  options={c.bankOptions}
                  loading={c.banks.loading}
                  error={c.banks.error?.message}
                  hasMore={!!c.banks.data?.next_cursor}
                />
              </Field>
            )}
            {c.action === "deposit" && (
              <Field
                id="cheque-deposit-bank"
                name="treasury_account_id"
                label="بانک مقصد (واگذاری جهت وصول)"
              >
                <Select
                  id="cheque-deposit-bank"
                  searchable
                  placeholder="انتخاب حساب بانکی"
                  value={c.depositTreasuryAccountId}
                  onValueChange={c.setDepositTreasuryAccountId}
                  options={[{ value: "", label: "انتخاب نشده" }, ...c.treasuryBankOptions]}
                  {...ENTITY_CREATE_PROPS.treasuryAccount}
                />
              </Field>
            )}
            {c.action === "endorse" && (
              <Field
                id="cheque-endorsee"
                name="endorsed_to"
                label="طرف واگذاری (خرج چک)"
                required
              >
                <Select
                  id="cheque-endorsee"
                  searchable
                  placeholder="انتخاب طرف حساب واگذاری"
                  value={c.endorsedTo}
                  {...ENTITY_CREATE_PROPS.counterparty}
                  onValueChange={c.setEndorsedTo}
                  options={c.counterpartyOptions}
                />
              </Field>
            )}
            <Field id="cheque-event-reason" name="reason" label="دلیل و شرح">
              <Textarea
                id="cheque-event-reason"
                required
                maxLength={1000}
                value={c.reason}
                onChange={(event) => c.setReason(event.target.value)}
              />
            </Field>
            <FormMessage error>{!c.workspace.periodId ? "دوره را از هدر انتخاب کنید." : c.command.error?.message}</FormMessage>
            <Button type="submit" busy={c.command.busy}>
              ثبت رویداد
            </Button>
          </Form>
        )}
        <h3 className="font-medium">سابقه چک</h3>
        {c.history.loading ? (
          <LoadingState variant="message" />
        ) : c.history.error ? (
          <ErrorState
            message={c.history.error.message}
          />
        ) : !c.history.data?.items.length ? (
          <EmptyState compact title="رویدادی ثبت نشده" />
        ) : (
          <>
            <ol className="space-y-3">
              {c.history.data.items.map((event) => (
                <li
                  key={event.id}
                  className="rounded-control border border-border p-4"
                >
                  <p>
                    {chequeActionLabels[event.action] || "رویداد"} ·{" "}
                    {displayDate(event.event_date)}
                  </p>
                  <p className="mt-2 break-words text-muted">{event.reason}</p>
                  {event.endorsed_to && <p className="mt-1 text-sm">طرف واگذاری <bdi>{event.endorsed_to}</bdi></p>}
                  {event.bank_reference && <p className="mt-1 text-sm">مرجع بانک <bdi>{event.bank_reference}</bdi></p>}
                </li>
              ))}
            </ol>
            <CursorPagination {...c.history} />
          </>
        )}
      </div>
    </Drawer>
  );
}
