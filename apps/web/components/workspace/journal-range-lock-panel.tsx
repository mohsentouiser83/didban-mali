"use client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { Input, Textarea } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  StatusMessage,
} from "@/components/ui/content-states";
import { useJournalLocks } from "@/hooks/use-journal-locks";
import { displayDate, persian } from "@/lib/utils";

export function JournalRangeLockPanel({
  periodId,
  periodClosed,
}: {
  periodId: string;
  periodClosed?: boolean;
}) {
  const c = useJournalLocks(periodId);
  const data = c.resource.data;

  return (
    <div className="space-y-5">
      <p className="text-sm text-muted">
        با دائم کردن اسناد بر اساس بازهٔ تاریخی یا شماره سند، امکان ثبت سند جدید، ویرایش، حذف یا برگشت/جایگزینی در محدودهٔ قفل‌شده مسدود می‌شود.
      </p>

      {c.resource.loading ? (
        <LoadingState label="در حال دریافت وضعیت قفل اسناد" />
      ) : c.resource.error ? (
        <ErrorState message={c.resource.error.message} />
      ) : (
        data && (
          <>
            {data.period_min_sequence != null && data.period_max_sequence != null ? (
              <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
                <span>
                  بازهٔ شماره اسناد قطعی این دوره: از{" "}
                  <strong className="text-foreground">
                    {persian(data.period_min_sequence)}
                  </strong>{" "}
                  تا{" "}
                  <strong className="text-foreground">
                    {persian(data.period_max_sequence)}
                  </strong>
                </span>
              </div>
            ) : (
              <StatusMessage tone="primary">
                هنوز سند قطعی‌ای در این دوره ثبت نشده است.
              </StatusMessage>
            )}

            {c.canLock && !periodClosed && (
              <Form
                onSubmit={(event) => {
                  event.preventDefault();
                  c.createLock();
                }}
                fieldErrors={c.command.error?.fields}
              >
                <Field id="journal-lock-kind" label="معیار دائم کردن اسناد" required>
                  <Select
                    id="journal-lock-kind"
                    value={c.kind}
                    onValueChange={(value) =>
                      c.setKind(value === "sequence_range" ? "sequence_range" : "date_range")
                    }
                    options={[
                      { value: "date_range", label: "بازهٔ تاریخی" },
                      { value: "sequence_range", label: "بازهٔ شماره سند (ردیف قطعی)" },
                    ]}
                  />
                </Field>

                {c.kind === "date_range" ? (
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Field id="journal-lock-from-date" label="از تاریخ" required>
                      <PersianDatePicker
                        id="journal-lock-from-date"
                        value={c.fromDate}
                        required
                        disabled={c.command.busy}
                        onChange={c.setFromDate}
                      />
                    </Field>
                    <Field id="journal-lock-to-date" label="تا تاریخ" required>
                      <PersianDatePicker
                        id="journal-lock-to-date"
                        value={c.toDate}
                        required
                        disabled={c.command.busy}
                        onChange={c.setToDate}
                      />
                    </Field>
                  </div>
                ) : (
                  <div className="grid gap-4 sm:grid-cols-2">
                    <Field id="journal-lock-from-seq" label="از شماره سند" required>
                      <Input
                        id="journal-lock-from-seq"
                        type="number"
                        min={1}
                        required
                        disabled={c.command.busy}
                        value={c.fromSequence}
                        onChange={(event) => c.setFromSequence(event.target.value)}
                      />
                    </Field>
                    <Field id="journal-lock-to-seq" label="تا شماره سند" required>
                      <Input
                        id="journal-lock-to-seq"
                        type="number"
                        min={1}
                        required
                        disabled={c.command.busy}
                        value={c.toSequence}
                        onChange={(event) => c.setToSequence(event.target.value)}
                      />
                    </Field>
                  </div>
                )}

                <Field id="journal-lock-reason" label="دلیل دائم کردن اسناد" required>
                  <Textarea
                    id="journal-lock-reason"
                    required
                    maxLength={1000}
                    disabled={c.command.busy}
                    value={c.reason}
                    onChange={(event) => c.setReason(event.target.value)}
                  />
                </Field>

                <FormMessage error>{c.command.error?.message}</FormMessage>

                <Button type="submit" busy={c.command.busy} disabled={c.lockDisabled}>
                  دائم کردن اسناد بازه
                </Button>
              </Form>
            )}

            <section className="space-y-3">
              <h3 className="font-medium">فهرست بازه‌های دائم‌شده</h3>
              {!data.items.length ? (
                <EmptyState compact title="هنوز بازه‌ای دائم نشده است" />
              ) : (
                <ol className="space-y-3">
                  {data.items.map((item) => (
                    <li
                      key={item.id}
                      className="rounded-control border border-border p-4 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={item.active ? "warning" : "neutral"}>
                            {item.active ? "دائم‌شده (قفل فعال)" : "بازگشایی‌شده"}
                          </Badge>
                          <span className="text-sm font-medium text-foreground">
                            {item.kind === "date_range"
                              ? `از ${displayDate(item.from_date)} تا ${displayDate(item.to_date)}`
                              : `اسناد شماره ${persian(item.from_sequence ?? 0)} تا ${persian(item.to_sequence ?? 0)}`}
                          </span>
                        </div>
                        <span className="text-xs text-muted">
                          {displayDate(item.created_at)}
                        </span>
                      </div>
                      <p className="text-sm text-muted">{item.reason}</p>
                      {!item.active && item.unlock_reason && (
                        <p className="text-xs text-muted">
                          دلیل بازگشایی ({displayDate(item.unlocked_at)}): {item.unlock_reason}
                        </p>
                      )}
                      {item.active && c.canUnlock && (
                        <div className="pt-2">
                          {c.unlockTarget?.id === item.id ? (
                            <div className="space-y-2 rounded-control border border-border bg-canvas/50 p-3">
                              <Field
                                id={`unlock-reason-${item.id}`}
                                label="دلیل بازگشایی قفل"
                                required
                              >
                                <Textarea
                                  id={`unlock-reason-${item.id}`}
                                  required
                                  maxLength={1000}
                                  value={c.unlockReason}
                                  disabled={c.command.busy}
                                  onChange={(event) => c.setUnlockReason(event.target.value)}
                                />
                              </Field>
                              <div className="flex flex-wrap gap-2">
                                <Button
                                  type="button"
                                  busy={c.command.busy}
                                  disabled={c.command.busy || !c.unlockReason.trim()}
                                  onClick={() => c.unlock(item)}
                                >
                                  تأیید بازگشایی
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  disabled={c.command.busy}
                                  onClick={() => {
                                    c.setUnlockTarget(null);
                                    c.setUnlockReason("");
                                  }}
                                >
                                  انصراف
                                </Button>
                              </div>
                            </div>
                          ) : (
                            <Button
                              type="button"
                              variant="secondary"
                              onClick={() => {
                                c.setUnlockTarget(item);
                                c.setUnlockReason("");
                              }}
                            >
                              بازگشایی قفل
                            </Button>
                          )}
                        </div>
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </section>
          </>
        )
      )}
    </div>
  );
}
