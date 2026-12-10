"use client";
import { CheckIcon, DotsThreeIcon, WarningIcon, XIcon } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TableRowHeader } from "@/components/ui/table";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import {
  accessActions,
  accessPresets,
  countAccessOverrides,
  effectiveModuleAccess,
  visibleAccessModules,
  type AccessAction,
  type AccessModule,
  type AccessPreset,
  type ModuleAccess,
} from "@/lib/module-access";

const choices = [
  { value: "default", label: "طبق نقش" },
  { value: "allow", label: "مجاز" },
  { value: "deny", label: "غیرمجاز" },
];

export function MemberModuleFields({
  value,
  role,
  disabled,
  businessMode,
  onChange,
  onPreset,
}: {
  value: ModuleAccess;
  role: string;
  disabled: boolean;
  businessMode?: "trading" | "service";
  onChange: (module: AccessModule, action: AccessAction, value: boolean | undefined) => void;
  onPreset: (modules: AccessModule[], preset: AccessPreset) => void;
}) {
  const modules = visibleAccessModules({ business_mode: businessMode });
  const allModules = modules.map((item) => item.value);
  const overrides = countAccessOverrides(value);
  const summary = accessActions.map(({ value: action, label }) => ({
    label,
    count: modules.filter(({ value: module }) => effectiveModuleAccess(role, value, module, action).allowed).length,
  }));
  return (
    <fieldset className="space-y-3 border-t border-border pt-4">
      <legend className="text-sm font-medium">دسترسی ماژولها</legend>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5" aria-label="خلاصه دسترسی نهایی">
          {summary.map((item) => (
            <Badge key={item.label}>
              {item.label}: {item.count.toLocaleString("fa-IR")} از {modules.length.toLocaleString("fa-IR")}
            </Badge>
          ))}
          <Badge tone={overrides ? "primary" : "neutral"}>
            {overrides ? `${overrides.toLocaleString("fa-IR")} تنظیم اختصاصی` : "همه طبق نقش"}
          </Badge>
        </div>
        <PresetMenu
          label="اعمال برای همه ماژولها"
          trigger={<Button variant="secondary" disabled={disabled}>اعمال گروهی</Button>}
          disabled={disabled}
          onSelect={(preset) => onPreset(allModules, preset)}
        />
      </div>
      <Legend />
      <Table
        title="ماتریس دسترسی ماژول‌ها و عملیات"
        aria-label="ماتریس دسترسی ماژولها و عملیات"
        columnControls={false}
        toolbarSearch={false}
        toolbarExport={false}
        className="min-w-[30rem]"
      >
        <TableHeader>
          <TableRow className="bg-canvas text-xs text-muted">
            <TableHead className="sticky start-0 bg-canvas px-3 py-2 text-start font-medium">ماژول</TableHead>
            {accessActions.map((action) => (
              <TableHead key={action.value} className="px-1 py-2 text-center font-medium">{action.label}</TableHead>
            ))}
            <TableHead className="px-1 py-2"><span className="sr-only">عملیات ردیف</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {modules.map(({ value: module, label: moduleLabel }) => {
            const viewBlocked = !effectiveModuleAccess(role, value, module, "view").allowed;
            return (
              <TableRow key={module}>
                <TableRowHeader className="sticky start-0 bg-surface px-3 py-1.5 text-start font-normal">
                  <span className="block">{moduleLabel}</span>
                  {viewBlocked && (
                    <span className="mt-0.5 flex items-center gap-1 text-xs text-warning">
                      <WarningIcon size={12} aria-hidden />
                      از منو پنهان میشود
                    </span>
                  )}
                  {module === "payroll" && (
                    <span className="mt-0.5 block text-xs text-muted">تابع مجوز مستقل حقوق نیز هست</span>
                  )}
                </TableRowHeader>
                {accessActions.map(({ value: action, label: actionLabel }) => (
                  <TableCell key={action} className="px-1 py-1.5 text-center">
                    <AccessCell
                      moduleLabel={moduleLabel}
                      actionLabel={actionLabel}
                      override={value[module]?.[action]}
                      {...effectiveModuleAccess(role, value, module, action)}
                      disabled={disabled}
                      onChange={(next) => onChange(module, action, next)}
                    />
                  </TableCell>
                ))}
                <TableCell className="px-1 py-1.5 text-center">
                  <PresetMenu
                    label={`تنظیم سریع ${moduleLabel}`}
                    disabled={disabled}
                    trigger={
                      <button
                        type="button"
                        disabled={disabled}
                        aria-label={`تنظیم سریع ${moduleLabel}`}
                        className="inline-flex size-11 items-center justify-center rounded-control text-muted outline-none transition-colors hover:bg-canvas hover:text-foreground focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50 motion-reduce:transition-none"
                      >
                        <DotsThreeIcon size={20} aria-hidden />
                      </button>
                    }
                    onSelect={(preset) => onPreset([module], preset)}
                  />
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </fieldset>
  );
}

function AccessCell({
  moduleLabel,
  actionLabel,
  override,
  allowed,
  explicit,
  disabled,
  onChange,
}: {
  moduleLabel: string;
  actionLabel: string;
  override: boolean | undefined;
  allowed: boolean;
  explicit: boolean;
  disabled: boolean;
  onChange: (value: boolean | undefined) => void;
}) {
  const state = allowed ? "مجاز" : "غیرمجاز";
  const source = explicit ? "تنظیم اختصاصی" : "طبق نقش";
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          disabled={disabled}
          aria-label={`${moduleLabel}، ${actionLabel}: ${state} (${source})`}
          className={cn(
            "inline-flex size-11 items-center justify-center rounded-control border outline-none transition-colors focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50 motion-reduce:transition-none",
            allowed ? "text-success" : "text-danger",
            explicit
              ? allowed
                ? "border-success/40 bg-success-soft"
                : "border-danger/40 bg-danger-soft"
              : "border-dashed border-border bg-surface opacity-85 hover:bg-canvas",
          )}
        >
          {allowed ? <CheckIcon size={18} weight={explicit ? "bold" : "regular"} aria-hidden /> : <XIcon size={18} weight={explicit ? "bold" : "regular"} aria-hidden />}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-56">
        <DropdownMenuLabel>{moduleLabel} — {actionLabel}</DropdownMenuLabel>
        <DropdownMenuRadioGroup
          value={override === undefined ? "default" : override ? "allow" : "deny"}
          onValueChange={(next) => onChange(next === "default" ? undefined : next === "allow")}
        >
          {choices.map((choice) => (
            <DropdownMenuRadioItem key={choice.value} value={choice.value}>{choice.label}</DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function PresetMenu({
  label,
  trigger,
  disabled,
  onSelect,
}: {
  label: string;
  trigger: React.ReactNode;
  disabled: boolean;
  onSelect: (preset: AccessPreset) => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild disabled={disabled}>{trigger}</DropdownMenuTrigger>
      <DropdownMenuContent className="w-56">
        <DropdownMenuLabel>{label}</DropdownMenuLabel>
        {accessPresets.map((preset, index) => (
          <div key={preset.value}>
            {index === accessPresets.length - 1 && <DropdownMenuSeparator />}
            <DropdownMenuItem onSelect={() => onSelect(preset.value)}>{preset.label}</DropdownMenuItem>
          </div>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function Legend() {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-label="راهنمای ماتریس">
      <li className="flex items-center gap-1.5"><span className="inline-flex size-5 items-center justify-center rounded border border-success/40 bg-success-soft text-success"><CheckIcon size={12} weight="bold" aria-hidden /></span>مجاز اختصاصی</li>
      <li className="flex items-center gap-1.5"><span className="inline-flex size-5 items-center justify-center rounded border border-danger/40 bg-danger-soft text-danger"><XIcon size={12} weight="bold" aria-hidden /></span>غیرمجاز اختصاصی</li>
      <li className="flex items-center gap-1.5"><span className="inline-flex size-5 items-center justify-center rounded border border-dashed border-border" aria-hidden />طبق نقش (خطچین)</li>
    </ul>
  );
}
