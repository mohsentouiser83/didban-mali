"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { EditableRowList } from "@/components/ui/editable-row-list";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import type {
  BlockFilter,
  BlockVisualization,
  CustomReportBlock,
  EntityFieldRegistry,
  ReportDataSource,
} from "@/lib/custom-reports";
import { OPERATOR_LABELS, VISUALIZATION_LABELS } from "@/lib/custom-reports";
import {
  ChartBarIcon,
  DatabaseIcon,
  FunnelIcon,
} from "@phosphor-icons/react";
import { persian } from "@/lib/utils";

interface BlockEditorProps {
  block: CustomReportBlock | null;
  isOpen: boolean;
  onClose: () => void;
  dataSources: ReportDataSource[];
  registry?: EntityFieldRegistry;
  onUpdate: (patch: Partial<CustomReportBlock>) => void;
  onAICompose?: (prompt: string) => void;
}

export function BlockEditor({
  block,
  isOpen,
  onClose,
  dataSources,
  registry,
  onUpdate,
}: BlockEditorProps) {
  const [activeTab, setActiveTab] = useState<"datasource" | "filters" | "viz">("datasource");

  if (!block || !isOpen) return null;


  function handleAddFilter() {
    if (!block || !registry || !registry.filterable.length) return;
    const firstField = registry.filterable[0];
    const newFilter: BlockFilter = {
      field: firstField.key,
      operator: "=",
      value: firstField.choices?.[0]?.value || "",
    };
    onUpdate({ filters: [...block.filters, newFilter] });
  }

  function handleUpdateFilter(index: number, patch: Partial<BlockFilter>) {
    if (!block) return;
    const nextFilters = [...block.filters];
    nextFilters[index] = { ...nextFilters[index], ...patch };
    onUpdate({ filters: nextFilters });
  }

  function handleRemoveFilter(index: number) {
    if (!block) return;
    onUpdate({ filters: block.filters.filter((_, i) => i !== index) });
  }

  function toggleColumn(key: string) {
    if (!block) return;
    const cur = block.columns || [];
    const next = cur.includes(key) ? cur.filter((c) => c !== key) : [...cur, key];
    onUpdate({ columns: next });
  }

  return (
    <Drawer open={isOpen} onOpenChange={(open) => !open && onClose()} title={`تنظیمات بلاک: ${block.title}`}>
      <div className="space-y-4">
        {/* Navigation Tabs */}
        <div className="flex border-b border-border pb-1">
          <button
            type="button"
            onClick={() => setActiveTab("datasource")}
            className={`flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 transition-colors ${
              activeTab === "datasource"
                ? "border-primary text-primary"
                : "border-transparent text-muted hover:text-foreground"
            }`}
          >
            <DatabaseIcon size={16} />
            منبع داده
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("filters")}
            className={`flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 transition-colors ${
              activeTab === "filters"
                ? "border-primary text-primary"
                : "border-transparent text-muted hover:text-foreground"
            }`}
          >
            <FunnelIcon size={16} />
            فیلترها ({block.filters.length})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("viz")}
            className={`flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 transition-colors ${
              activeTab === "viz"
                ? "border-primary text-primary"
                : "border-transparent text-muted hover:text-foreground"
            }`}
          >
            <ChartBarIcon size={16} />
            نمایش و ستون‌ها
          </button>
        </div>

        {/* Tab 1: Data Source */}
        {activeTab === "datasource" && (
          <div className="space-y-4">
            <Field id="block-title" label="عنوان بلاک" required>
              <Input
                id="block-title"
                value={block.title}
                onChange={(e) => onUpdate({ title: e.target.value })}
                placeholder="عنوان این بخش از گزارش"
              />
            </Field>

            <Field id="block-entity" label="انتخاب منبع داده (Data Source)" required>
              <Select
                id="block-entity"
                value={block.entity_type}
                onValueChange={(val) => {
                  onUpdate({
                    entity_type: val,
                    filters: [],
                    columns: [],
                    group_by: null,
                  });
                }}
                options={dataSources.map((ds) => ({
                  value: ds.value,
                  label: `${ds.label_fa} (${ds.group})`,
                }))}
              />
            </Field>

          </div>
        )}

        {/* Tab 2: Filters */}
        {activeTab === "filters" && (
          <EditableRowList
            title="شروط فیلتر داده‌ها"
            items={block.filters}
            addLabel="افزودن شرط"
            rowTitle={(_, idx) => `شرط ${persian(idx + 1)}`}
            emptyText="شرطی تعریف نشده است."
            onAdd={handleAddFilter}
            onRemove={(_, idx) => handleRemoveFilter(idx)}
            renderRow={(flt, idx) => {
              const fDef = registry?.filterable.find((f) => f.key === flt.field);
              return (
                <div className="flex flex-wrap items-center gap-2">
                  {/* Field */}
                  <div className="w-40">
                    <Select
                      aria-label={`فیلد شرط ${idx + 1}`}
                      placeholder="انتخاب فیلد"
                      value={flt.field}
                      onValueChange={(val) => {
                        const newFDef = registry?.filterable.find((f) => f.key === val);
                        handleUpdateFilter(idx, {
                          field: val,
                          value: newFDef?.choices?.[0]?.value || "",
                        });
                      }}
                      options={(registry?.filterable || []).map((f) => ({
                        value: f.key,
                        label: f.label_fa,
                      }))}
                    />
                  </div>

                  {/* Operator */}
                  <div className="w-32">
                    <Select
                      aria-label={`عملگر شرط ${idx + 1}`}
                      placeholder="عملگر"
                      value={flt.operator}
                      onValueChange={(op) => handleUpdateFilter(idx, { operator: op })}
                      options={(fDef?.supported_operators || ["="]).map((op) => ({
                        value: op,
                        label: OPERATOR_LABELS[op] || op,
                      }))}
                    />
                  </div>

                  {/* Value */}
                  <div className="flex-1 min-w-[140px]">
                    {fDef?.choices && fDef.choices.length > 0 ? (
                      <Select
                        aria-label={`مقدار شرط ${idx + 1}`}
                        placeholder="انتخاب مقدار"
                        value={String(flt.value)}
                        onValueChange={(val) => handleUpdateFilter(idx, { value: val })}
                        options={fDef.choices.map((c) => ({
                          value: c.value,
                          label: c.label,
                        }))}
                      />
                    ) : fDef?.field_type === "boolean" ? (
                      <Select
                        aria-label={`مقدار شرط ${idx + 1}`}
                        placeholder="انتخاب بله/خیر"
                        value={String(flt.value)}
                        onValueChange={(val) => handleUpdateFilter(idx, { value: val === "true" })}
                        options={[
                          { value: "true", label: "بله" },
                          { value: "false", label: "خیر" },
                        ]}
                      />
                    ) : (
                      <Field id={`block-filter-val-${idx}`} label="مقدار شرط">
                        <Input
                          id={`block-filter-val-${idx}`}
                          value={String(flt.value ?? "")}
                          onChange={(e) => handleUpdateFilter(idx, { value: e.target.value })}
                          placeholder="مقدار شرط"
                        />
                      </Field>
                    )}
                  </div>
                </div>
              );
            }}
          />
        )}

        {/* Tab 3: Visualization & Columns */}
        {activeTab === "viz" && (
          <div className="space-y-4">
            <Field id="block-viz" label="نوع نمایش (Visualization)" required>
              <Select
                id="block-viz"
                value={block.visualization}
                onValueChange={(val) => onUpdate({ visualization: val as BlockVisualization })}
                options={Object.entries(VISUALIZATION_LABELS).map(([v, lbl]) => ({
                  value: v,
                  label: lbl,
                }))}
              />
            </Field>

            {/* Table Columns Selection */}
            {block.visualization === "data_table" && (
              <div className="space-y-2">
                <span className="text-xs font-medium text-foreground">ستون‌های جدول</span>
                <div className="grid grid-cols-2 gap-2 max-h-48 overflow-y-auto rounded-control border border-border p-3">
                  {(registry?.selectable || []).map((col) => {
                    const isChecked = (block.columns || []).includes(col.key);
                    return (
                      <Checkbox
                        key={col.key}
                        id={`col-${col.key}`}
                        checked={isChecked}
                        onCheckedChange={() => toggleColumn(col.key)}
                        label={col.label_fa}
                      />
                    );
                  })}
                </div>
              </div>
            )}

            {/* Group By & Aggregation for Charts */}
            {block.visualization !== "data_table" && block.visualization !== "metric_strip" && (
              <div className="grid grid-cols-2 gap-3">
                <Field id="block-groupby" label="گروه‌بندی بر اساس محور">
                  <Select
                    id="block-groupby"
                    value={block.group_by || ""}
                    onValueChange={(val) => onUpdate({ group_by: val })}
                    options={(registry?.groupable || registry?.selectable || []).map((g) => ({
                      value: g.key,
                      label: g.label_fa,
                    }))}
                  />
                </Field>

                <Field id="block-agg" label="تابع محاسبه تجمیعی" required>
                  <Select
                    id="block-agg"
                    value={block.aggregation?.function || "count"}
                    onValueChange={(val) =>
                      onUpdate({
                        aggregation: {
                          function: val as "count" | "sum" | "avg",
                          field: val === "count" ? null : block.aggregation?.field,
                        },
                      })
                    }
                    options={[
                      { value: "count", label: "تعداد ردیف‌ها (Count)" },
                      { value: "sum", label: "مجموع مبالغ (Sum)" },
                      { value: "avg", label: "میانگین (Average)" },
                    ]}
                  />
                </Field>
              </div>
            )}
          </div>
        )}

        <div className="flex justify-end pt-3 border-t border-border">
          <Button variant="primary" className="w-full" onClick={onClose}>
            بستن و اعمال
          </Button>
        </div>
      </div>
    </Drawer>
  );
}
