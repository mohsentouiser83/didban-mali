"use client";
import { CheckIcon, MinusIcon } from "@phosphor-icons/react";
import * as Primitive from "@radix-ui/react-checkbox";
import { cn } from "@/lib/utils";

export function Checkbox({
  id,
  checked,
  onCheckedChange,
  label,
  disabled = false,
  hideLabel = false,
  compact = false,
}: {
  id?: string;
  checked: boolean | "indeterminate";
  onCheckedChange: (checked: boolean) => void;
  label: string;
  disabled?: boolean;
  hideLabel?: boolean;
  compact?: boolean;
}) {
  return (
    <label
      htmlFor={id}
      className={cn(
        "flex items-center rounded-control transition-colors duration-200 ease-interface has-[:enabled]:cursor-pointer has-[:enabled]:hover:bg-primary-soft/50 has-[:focus-visible]:bg-primary-soft/50 has-[:disabled]:cursor-not-allowed motion-reduce:transition-none",
        compact ? "min-h-9 justify-center p-1.5" : "min-h-12 gap-3 px-2 py-2",
      )}
    >
      <Primitive.Root
        id={id}
        checked={checked}
        disabled={disabled}
        aria-label={hideLabel ? label : undefined}
        onCheckedChange={(value) => onCheckedChange(value === true)}
        className="grid size-5 shrink-0 place-items-center rounded-md border border-border bg-surface text-white outline-none transition-[color,background-color,border-color,box-shadow] duration-200 ease-interface motion-reduce:transition-none focus-visible:ring-2 focus-visible:ring-primary data-[state=checked]:border-primary data-[state=checked]:bg-primary data-[state=indeterminate]:border-primary data-[state=indeterminate]:bg-primary disabled:opacity-50"
      >
        <Primitive.Indicator className="motion-safe:animate-fade-in">
          {checked === "indeterminate" ? (
            <MinusIcon size={14} weight="bold" aria-hidden />
          ) : (
            <CheckIcon size={15} weight="bold" aria-hidden />
          )}
        </Primitive.Indicator>
      </Primitive.Root>
      <span className={hideLabel ? "sr-only" : undefined}>{label}</span>
    </label>
  );
}
