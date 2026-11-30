"use client";

import type { ReactNode, Ref } from "react";
import { ArrowLeftIcon, ArrowRightIcon, CheckIcon } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import { cn, persian } from "@/lib/utils";

export interface WizardStep {
  readonly id: string;
  readonly label: string;
}

export function WizardStepper({
  steps,
  currentStep,
  ariaLabel = "مراحل",
  className,
}: {
  steps: readonly WizardStep[];
  currentStep: string;
  ariaLabel?: string;
  className?: string;
}) {
  const currentIndex = Math.max(
    0,
    steps.findIndex((step) => step.id === currentStep),
  );

  return (
    <ol
      aria-label={ariaLabel}
      className={cn(
        "grid gap-2 border-b border-border pb-5 sm:gap-4",
        steps.length <= 2 ? "grid-cols-2" : "grid-cols-2 sm:grid-cols-3",
        className,
      )}
    >
      {steps.map(({ id, label }, index) => {
        const current = id === currentStep;
        const completed = index < currentIndex;
        return (
          <li
            key={id}
            aria-current={current ? "step" : undefined}
            className={cn(
              "flex min-w-0 items-center gap-2 rounded-control px-2 py-2 text-xs font-medium sm:px-4 sm:text-sm",
              current ? "bg-primary-soft text-primary" : "text-muted",
            )}
          >
            <span
              className={cn(
                "grid size-7 shrink-0 place-items-center rounded-full border border-current",
                current && "bg-primary text-white",
              )}
            >
              {completed ? (
                <CheckIcon size={16} aria-hidden />
              ) : (
                persian(index + 1)
              )}
            </span>
            <span>
              {label}
              {completed && <span className="sr-only">، تکمیل شد</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

export function WizardStepPanel({
  stepKey,
  heading,
  headingId,
  headingRef,
  hideHeading = false,
  children,
  className,
}: {
  stepKey: string;
  heading?: string;
  headingId?: string;
  headingRef?: Ref<HTMLHeadingElement>;
  hideHeading?: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      key={stepKey}
      className={cn("space-y-5 motion-safe:animate-page-reveal", className)}
    >
      {heading && (
        <h2
          id={headingId}
          ref={headingRef}
          tabIndex={-1}
          className={cn(
            "outline-none",
            hideHeading ? "sr-only" : "text-lg font-medium",
          )}
        >
          {heading}
        </h2>
      )}
      {children}
    </div>
  );
}

export function WizardActions({
  isFirstStep,
  isLastStep,
  onPrev,
  prevLabel = "مرحلهٔ قبل",
  nextLabel = "مرحلهٔ بعد",
  submitLabel = "ذخیره پیش‌نویس",
  busy = false,
  nextDisabled = false,
  submitDisabled = false,
  className,
}: {
  isFirstStep: boolean;
  isLastStep: boolean;
  onPrev?: () => void;
  prevLabel?: string;
  nextLabel?: string;
  submitLabel?: string;
  busy?: boolean;
  nextDisabled?: boolean;
  submitDisabled?: boolean;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-wrap gap-3 border-t border-border pt-4",
        isFirstStep ? "justify-end" : "justify-between",
        className,
      )}
    >
      {!isFirstStep && (
        <Button variant="secondary" disabled={busy} onClick={onPrev}>
          <ArrowRightIcon size={16} aria-hidden /> {prevLabel}
        </Button>
      )}
      {isLastStep ? (
        <Button type="submit" busy={busy} disabled={submitDisabled}>
          {submitLabel}
        </Button>
      ) : (
        <Button type="submit" disabled={nextDisabled}>
          {nextLabel} <ArrowLeftIcon size={16} aria-hidden />
        </Button>
      )}
    </div>
  );
}
