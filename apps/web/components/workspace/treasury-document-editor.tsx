"use client";

import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Field, FormMessage } from "@/components/ui/field";
import { Form } from "@/components/ui/form";
import { AmountInput, Input } from "@/components/ui/input";
import { PersianDatePicker } from "@/components/ui/persian-date-picker";
import { Select, type SelectOption } from "@/components/ui/select";
import { ENTITY_CREATE_PROPS } from "@/lib/entity-create-links";
import type { ToolInputRow, useTreasuryDocuments } from "@/hooks/use-treasury-documents";
import type { TreasuryDirection, TreasuryToolKind } from "@/lib/treasury-documents";

export function createEmptyToolRow(toolKind: TreasuryToolKind = "cash"): ToolInputRow {
  return {
    key: Date.now() + Math.floor(Math.random() * 1000),
    tool_kind: toolKind,
    treasury_account_id: "",
    cheque_id: "",
    chequebook_id: "",
    cheque_number: "",
    sayad_id: "",
    bank_name: "",
    branch_name: "",
    issuer_name: "",
    issue_date: "",
    due_date: "",
    amount: "",
    reference: "",
  };
}

export function TreasuryToolRowFields({
  tool,
  idx,
  direction,
  taOptions,
  chequeOptions,
  chequebookOptions,
  onUpdate,
}: {
  tool: ToolInputRow;
  idx: number;
  direction: TreasuryDirection;
  taOptions: (kind: TreasuryToolKind) => SelectOption[];
  chequeOptions: SelectOption[];
  chequebookOptions: SelectOption[];
  onUpdate: (patch: Partial<ToolInputRow>) => void;
}) {
  return (
    <div className="space-y-2">
      <div className="grid items-end gap-2 sm:grid-cols-4">
        <Field id={`tool-kind-${tool.key}`} label={`روش دریافت / پرداخت${idx > 0 ? ` ${idx + 1}` : ""}`} required>
          <Select
            id={`tool-kind-${tool.key}`}
            value={tool.tool_kind}
            onValueChange={(v) =>
              onUpdate({
                tool_kind: v as ToolInputRow["tool_kind"],
                treasury_account_id: "",
                cheque_id: "",
                chequebook_id: "",
              })
            }
            options={[
              { value: "bank_transfer", label: "حواله بانکی" },
              { value: "cash", label: "نقد / صندوق / تنخواه" },
              { value: "cheque", label: "چک" },
              { value: "other", label: "سایر" },
            ]}
          />
        </Field>
        <Field
          id={`tool-account-${tool.key}`}
          label={
            tool.tool_kind === "cash"
              ? "صندوق یا تنخواه"
              : tool.tool_kind === "bank_transfer"
                ? "حساب بانکی"
                : "حساب خزانه"
          }
        >
          <Select
            id={`tool-account-${tool.key}`}
            searchable
            placeholder="انتخاب حساب خزانه"
            value={tool.treasury_account_id}
            onValueChange={(v) => onUpdate({ treasury_account_id: v })}
            options={taOptions(tool.tool_kind)}
            {...ENTITY_CREATE_PROPS.treasuryAccount}
          />
        </Field>
        <Field id={`tool-amount-${tool.key}`} label="مبلغ (ریال)" required>
          <AmountInput
            id={`tool-amount-${tool.key}`}
            placeholder="مبلغ به ریال"
            value={tool.amount}
            onValueChange={(v) => onUpdate({ amount: v })}
          />
        </Field>
        <Field id={`tool-ref-${tool.key}`} label="شماره پیگیری / مدرک">
          <Input
            id={`tool-ref-${tool.key}`}
            placeholder="شماره پیگیری / مدرک (اختیاری)"
            value={tool.reference}
            onChange={(e) => onUpdate({ reference: e.target.value })}
          />
        </Field>
      </div>
      {tool.tool_kind === "cheque" && (
        <div className="space-y-2 rounded-lg border border-border/70 bg-canvas/50 p-2.5">
          <div className="grid gap-2 sm:grid-cols-2">
            <Field id={`tool-cheque-${tool.key}`} label="چک صیادی">
              <Select
                id={`tool-cheque-${tool.key}`}
                searchable
                placeholder="ثبت چک جدید یا انتخاب چک موجود"
                value={tool.cheque_id}
                onValueChange={(v) => onUpdate({ cheque_id: v })}
                options={chequeOptions}
              />
            </Field>
            <Field id={`tool-due-${tool.key}`} label="تاریخ سررسید" required={!tool.cheque_id}>
              <PersianDatePicker
                id={`tool-due-${tool.key}`}
                value={tool.due_date}
                onChange={(d) => onUpdate({ due_date: d })}
              />
            </Field>
          </div>
          {!tool.cheque_id && (
            <div className="grid gap-2 sm:grid-cols-3">
              {direction === "payment" && chequebookOptions.length > 0 && (
                <Field id={`tool-chequebook-${tool.key}`} label="دسته‌چک شرکت">
                  <Select
                    id={`tool-chequebook-${tool.key}`}
                    searchable
                    placeholder="انتخاب دسته‌چک"
                    value={tool.chequebook_id}
                    onValueChange={(v) => onUpdate({ chequebook_id: v })}
                    options={[{ value: "", label: "بدون انتخاب دسته‌چک" }, ...chequebookOptions]}
                    {...ENTITY_CREATE_PROPS.chequebook}
                  />
                </Field>
              )}
              <Field id={`tool-chq-num-${tool.key}`} label="شماره چک" required>
                <Input
                  id={`tool-chq-num-${tool.key}`}
                  dir="ltr"
                  placeholder="شماره برگه چک"
                  value={tool.cheque_number}
                  onChange={(e) => onUpdate({ cheque_number: e.target.value })}
                />
              </Field>
              <Field id={`tool-chq-sayad-${tool.key}`} label="شناسه صیادی (۱۶ رقم)">
                <Input
                  id={`tool-chq-sayad-${tool.key}`}
                  dir="ltr"
                  maxLength={16}
                  inputMode="numeric"
                  placeholder="شناسه ۱۶ رقمی صیادی"
                  value={tool.sayad_id}
                  onChange={(e) => onUpdate({ sayad_id: e.target.value })}
                />
              </Field>
              {!tool.chequebook_id && (
                <>
                  <Field id={`tool-chq-bank-${tool.key}`} label="نام بانک">
                    <Input
                      id={`tool-chq-bank-${tool.key}`}
                      placeholder="نام بانک"
                      value={tool.bank_name}
                      onChange={(e) => onUpdate({ bank_name: e.target.value })}
                    />
                  </Field>
                  <Field id={`tool-chq-branch-${tool.key}`} label="نام شعبه">
                    <Input
                      id={`tool-chq-branch-${tool.key}`}
                      placeholder="نام شعبه"
                      value={tool.branch_name}
                      onChange={(e) => onUpdate({ branch_name: e.target.value })}
                    />
                  </Field>
                </>
              )}
              {direction === "receipt" && (
                <Field id={`tool-chq-issuer-${tool.key}`} label="صاحب / صادرکننده چک">
                  <Input
                    id={`tool-chq-issuer-${tool.key}`}
                    placeholder="نام صاحب چک"
                    value={tool.issuer_name}
                    onChange={(e) => onUpdate({ issuer_name: e.target.value })}
                  />
                </Field>
              )}
              <Field id={`tool-chq-issue-${tool.key}`} label="تاریخ صدور">
                <PersianDatePicker
                  id={`tool-chq-issue-${tool.key}`}
                  value={tool.issue_date}
                  onChange={(d) => onUpdate({ issue_date: d })}
                />
              </Field>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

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
    "chequebookOptions" |
    "chequeOptions" |
    "submitCreate"
  > }) {
  const {
    workspace,
    cmd,
    createOpen,
    setCreateOpen,
    createClientError,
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
    chequebookOptions,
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
              <Select id="tr-party" searchable value={partyId} onValueChange={setPartyId} options={cpOptions} {...ENTITY_CREATE_PROPS.counterparty} />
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
              setTools((prev) => [...prev, createEmptyToolRow("cash")])
            }
            canRemove={tools.length > 1}
            onRemove={(tool) => setTools((prev) => prev.filter((r) => r.key !== tool.key))}
            renderRow={(tool, idx) => (
              <TreasuryToolRowFields
                tool={tool}
                idx={idx}
                direction={direction}
                taOptions={taOptions}
                chequeOptions={chequeOptions}
                chequebookOptions={chequebookOptions}
                onUpdate={(patch) =>
                  setTools((prev) => prev.map((r) => (r.key === tool.key ? { ...r, ...patch } : r)))
                }
              />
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
