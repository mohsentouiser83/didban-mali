"use client";

import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select } from "@/components/ui/select";
import { ToolInputRow } from "@/hooks/use-treasury-documents";
import type { useTreasuryDocuments } from "@/hooks/use-treasury-documents";

export function TreasuryDocumentEditor({ view }: { view: Pick<ReturnType<typeof useTreasuryDocuments>,
    "workspace" |
    "canCreateParty" |
    "counterparties" |
    "cmd" |
    "createOpen" |
    "setCreateOpen" |
    "createClientError" |
    "setPartyQuickCreateOpen" |
    "direction" |
    "setDirection" |
    "docDate" |
    "setDocDate" |
    "partyId" |
    "setPartyId" |
    "description" |
    "setDescription" |
    "tools" |
    "setTools" |
    "cpOptions" |
    "taOptions" |
    "bankMovementOptions" |
    "chequeOptions" |
    "submitCreate"
  > }) {
  const {
    workspace,
    canCreateParty,
    counterparties,
    cmd,
    createOpen,
    setCreateOpen,
    createClientError,
    setPartyQuickCreateOpen,
    direction,
    setDirection,
    docDate,
    setDocDate,
    partyId,
    setPartyId,
    description,
    setDescription,
    tools,
    setTools,
    cpOptions,
    taOptions,
    bankMovementOptions,
    chequeOptions,
    submitCreate,
  } = view;
  return (
    <Drawer
        open={createOpen}
        onOpenChange={(open) => { if (!open && !cmd.busy) setCreateOpen(false); }}
        title="ثبت دریافت و پرداخت"
        className="sm:max-w-3xl"
      >
        <Form onSubmit={(e) => { e.preventDefault(); submitCreate(); }}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id="tr-dir" label="نوع سند" required>
              <Select
                id="tr-dir"
                value={direction}
                onValueChange={(v) => setDirection(v as "receipt" | "payment")}
                options={[{ value: "receipt", label: "دریافت" }, { value: "payment", label: "پرداخت" }]}
              />
            </Field>
            <Field id="tr-date" label="تاریخ" required>
              <PersianDatePicker id="tr-date" value={docDate} onChange={setDocDate} />
            </Field>
            <Field id="tr-party" label="طرف حساب" required>
              <Select id="tr-party" searchable value={partyId} onValueChange={setPartyId} options={cpOptions} />
            </Field>
            <Field id="tr-desc" label="شرح">
              <Input
                id="tr-desc"
                placeholder="توضیحات سند (اختیاری)"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </Field>
          </div>
          <EditableRowList
            title="اقلام دریافت و پرداخت"
            items={tools}
            getKey={(tool) => tool.key}
            className="rounded-xl border border-border p-3"
            onAdd={() =>
              setTools((prev) => [
                ...prev,
                {
                  key: Date.now(),
                  tool_kind: "cash",
                  treasury_account_id: "",
                  bank_movement_id: "",
                  cheque_id: "",
                  due_date: "",
                  amount: "",
                  reference: "",
                },
              ])
            }
            canRemove={tools.length > 1}
            onRemove={(tool) => setTools((prev) => prev.filter((r) => r.key !== tool.key))}
            renderRow={(tool, idx) => (
              <div className="space-y-2">
                <div className="grid items-end gap-2 sm:grid-cols-4">
                  <Select
                    label={`روش دریافت / پرداخت ${idx + 1}`}
                    value={tool.tool_kind}
                    onValueChange={(v) =>
                      setTools((prev) =>
                        prev.map((r) =>
                          r.key === tool.key
                            ? { ...r, tool_kind: v as ToolInputRow["tool_kind"], treasury_account_id: "", bank_movement_id: "", cheque_id: "" }
                            : r,
                        ),
                      )
                    }
                    options={[
                      { value: "bank_transfer", label: "حواله بانکی" },
                      { value: "cash", label: "نقد / صندوق" },
                      { value: "cheque", label: "چک" },
                      { value: "card", label: "کارت / کارت‌خوان" },
                      { value: "other", label: "سایر" },
                    ]}
                  />
                  <Select
                    label={tool.tool_kind === "card" ? `کارت‌خوان یا حساب خزانه ${idx + 1}` : `حساب خزانه ${idx + 1}`}
                    searchable
                    placeholder="انتخاب حساب خزانه"
                    value={tool.treasury_account_id}
                    onValueChange={(v) =>
                      setTools((prev) => prev.map((r) => r.key === tool.key ? { ...r, treasury_account_id: v } : r))
                    }
                    options={taOptions(tool.tool_kind)}
                  />
                  <Field id={`tool-amount-${tool.key}`} label={`مبلغ ردیف ${idx + 1} (ریال)`} required>
                    <AmountInput
                      id={`tool-amount-${tool.key}`}
                      placeholder="مبلغ به ریال"
                      value={tool.amount}
                      onValueChange={(v) =>
                        setTools((prev) => prev.map((r) => r.key === tool.key ? { ...r, amount: v } : r))
                      }
                    />
                  </Field>
                  <Field id={`tool-ref-${tool.key}`} label="شماره پیگیری / مدرک">
                    <Input
                      id={`tool-ref-${tool.key}`}
                      placeholder="شماره پیگیری / مدرک"
                      value={tool.reference}
                      onChange={(e) =>
                        setTools((prev) => prev.map((r) => r.key === tool.key ? { ...r, reference: e.target.value } : r))
                      }
                    />
                  </Field>
                </div>
                {(tool.tool_kind === "bank_transfer" || tool.tool_kind === "card") && (
                  <Select
                    label={`گردش بانکی ردیف ${idx + 1}`}
                    searchable
                    placeholder="انتخاب گردش بانکی"
                    value={tool.bank_movement_id}
                    onValueChange={(v) =>
                      setTools((prev) => prev.map((r) => r.key === tool.key ? { ...r, bank_movement_id: v } : r))
                    }
                    options={bankMovementOptions}
                  />
                )}
                {tool.tool_kind === "cheque" && (
                  <div className="grid gap-2 sm:grid-cols-2">
                    <Select
                      label={`چک صیادی ردیف ${idx + 1}`}
                      searchable
                      placeholder="انتخاب چک"
                      value={tool.cheque_id}
                      onValueChange={(v) =>
                        setTools((prev) => prev.map((r) => r.key === tool.key ? { ...r, cheque_id: v } : r))
                      }
                      options={chequeOptions}
                    />
                    <Field id={`tool-due-${tool.key}`} label="تاریخ سررسید">
                      <PersianDatePicker
                        id={`tool-due-${tool.key}`}
                        value={tool.due_date}
                        onChange={(d) =>
                          setTools((prev) => prev.map((r) => r.key === tool.key ? { ...r, due_date: d } : r))
                        }
                      />
                    </Field>
                  </div>
                )}
              </div>
            )}
          />
          <FormMessage error>{createClientError || cmd.error?.message}</FormMessage>
          <Button type="submit" busy={cmd.busy} disabled={!partyId || !workspace.periodId}>
            ثبت پیش‌نویس سند خزانه
          </Button>
        </Form>
      </Drawer>
  );
}
