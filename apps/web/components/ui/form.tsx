"use client";
import { cn } from "@/lib/utils";
import {
  createContext,
  useContext,
  useState,
  type FormHTMLAttributes,
} from "react";
import {
  FormProvider,
  type FieldValues,
  type UseFormReturn,
} from "react-hook-form";
const ValidationContext = createContext<Record<string, string>>({});
export function useFormErrors() {
  return useContext(ValidationContext);
}
const FOCUSABLE_SELECTOR = [
  'input:not([disabled]):not([type="hidden"]):not([tabindex="-1"])',
  'textarea:not([disabled]):not([tabindex="-1"])',
  'select:not([disabled]):not([tabindex="-1"])',
  'button[role="combobox"]:not([disabled]):not([tabindex="-1"])',
  'button[role="checkbox"]:not([disabled]):not([tabindex="-1"])',
  'button[role="switch"]:not([disabled]):not([tabindex="-1"])',
  'button[type="submit"]:not([disabled]):not([tabindex="-1"])',
].join(", ");

function isFocusableVisible(el: HTMLElement): boolean {
  if (el.closest('[hidden], [aria-hidden="true"]')) return false;
  const style = getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden") return false;
  if (typeof el.checkVisibility === "function") {
    return el.checkVisibility({ checkVisibilityCSS: true });
  }
  return true;
}

function findNextFocusable(
  form: HTMLFormElement,
  target: HTMLElement,
  key: string,
): HTMLElement | undefined {
  const focusables = Array.from(
    form.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
  ).filter(isFocusableVisible);

  const idx = focusables.indexOf(target);
  if (idx === -1) return undefined;

  const dir = getComputedStyle(form).direction || "rtl";

  if (key === "ArrowLeft" || key === "ArrowRight") {
    const isNext = dir === "rtl" ? key === "ArrowLeft" : key === "ArrowRight";
    return focusables[idx + (isNext ? 1 : -1)];
  }

  const isDown = key === "ArrowDown";
  const currentRect = target.getBoundingClientRect();
  const hasLayout = currentRect.width > 0 && currentRect.height > 0;

  if (hasLayout) {
    const currentY = currentRect.top + currentRect.height / 2;
    const currentX = currentRect.left + currentRect.width / 2;
    const rowTolerance = 6;

    const candidates = focusables
      .map((el) => ({ el, rect: el.getBoundingClientRect() }))
      .filter(({ el, rect }) => {
        if (el === target || rect.width === 0 || rect.height === 0) return false;
        const y = rect.top + rect.height / 2;
        return isDown ? y > currentY + rowTolerance : y < currentY - rowTolerance;
      });

    if (candidates.length > 0) {
      candidates.sort((a, b) => {
        const ay = a.rect.top + a.rect.height / 2;
        const by = b.rect.top + b.rect.height / 2;
        const dyA = Math.abs(ay - currentY);
        const dyB = Math.abs(by - currentY);
        if (Math.abs(dyA - dyB) > rowTolerance) return dyA - dyB;
        const ax = a.rect.left + a.rect.width / 2;
        const bx = b.rect.left + b.rect.width / 2;
        return Math.abs(ax - currentX) - Math.abs(bx - currentX);
      });
      return candidates[0].el;
    }
  }

  return focusables[idx + (isDown ? 1 : -1)];
}

export function Form<T extends FieldValues = FieldValues>({
  onSubmit,
  children,
  className,
  fieldErrors,
  methods,
  ref,
  ...props
}: FormHTMLAttributes<HTMLFormElement> & {
  ref?: React.Ref<HTMLFormElement>;
  fieldErrors?: Record<string, string>;
  methods?: UseFormReturn<T>;
}) {
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [corrections, setCorrections] = useState<{
    source?: Record<string, string>;
    keys: string[];
  }>({ keys: [] });
  const hidden = corrections.source === fieldErrors ? corrections.keys : [];
  const visibleExternal = Object.fromEntries(
    Object.entries(fieldErrors || {}).filter(([key]) => !hidden.includes(key)),
  );
  const rhfErrors: Record<string, string> = {};
  if (methods) {
    for (const [key, value] of Object.entries(methods.formState.errors)) {
      if (value && typeof value === "object" && "message" in value && typeof value.message === "string" && value.message) {
        rhfErrors[key] = value.message;
      }
    }
  }
  const formElement = (
    <ValidationContext.Provider value={{ ...visibleExternal, ...rhfErrors, ...errors }}>
      <form
        ref={ref}
        {...props}
        noValidate
        className={cn("space-y-5", className)}
        onKeyDown={(event) => {
          props.onKeyDown?.(event);
          if (event.defaultPrevented) return;
          if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
            event.preventDefault();
            event.currentTarget.requestSubmit();
            return;
          }
          if (event.altKey || event.ctrlKey || event.metaKey) return;
          const key = event.key;
          if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"].includes(key)) return;
          const target = event.target as HTMLElement | null;
          if (!target) return;
          if (target.closest('[aria-expanded="true"]') || target.getAttribute("aria-expanded") === "true") return;
          if (target instanceof HTMLTextAreaElement && (key === "ArrowUp" || key === "ArrowDown")) return;
          const isTextInput =
            (target instanceof HTMLInputElement && !["checkbox", "radio", "button", "submit"].includes(target.type)) ||
            target instanceof HTMLTextAreaElement;
          if (isTextInput && (key === "ArrowLeft" || key === "ArrowRight")) {
            const len = target.value.length;
            const start = target.selectionStart ?? 0;
            const end = target.selectionEnd ?? 0;
            if (start !== end) return;
            const dir = getComputedStyle(target).direction || "rtl";
            const forwardKey = dir === "rtl" ? "ArrowLeft" : "ArrowRight";
            if (key === forwardKey && start < len) return;
            if (key !== forwardKey && start > 0) return;
          }
          const nextEl = findNextFocusable(event.currentTarget, target, key);
          if (nextEl) {
            event.preventDefault();
            nextEl.focus();
          }
        }}
        onSubmit={(event) => {
          if (methods) {
            onSubmit?.(event);
            return;
          }
          const fields = Array.from(event.currentTarget.elements).filter(
            (node): node is HTMLInputElement | HTMLTextAreaElement =>
              node instanceof HTMLInputElement ||
              node instanceof HTMLTextAreaElement,
          );
          const next: Record<string, string> = {};
          for (const field of fields) {
            if (field.required && !field.value.trim())
              next[field.id] = "این مورد را وارد کنید.";
            else if (!field.validity.valid)
              next[field.id] =
                field.type === "email"
                  ? "ایمیل معتبر وارد کنید."
                  : field.validity.tooShort
                    ? `حداقل ${field.minLength} نویسه وارد کنید.`
                    : "مقدار معتبر وارد کنید.";
            field.setAttribute("aria-invalid", String(Boolean(next[field.id])));
            if (next[field.id]) {
              const descriptions = new Set(
                (field.getAttribute("aria-describedby") || "")
                  .split(" ")
                  .filter(Boolean),
              );
              descriptions.add(`${field.id}-error`);
              field.setAttribute(
                "aria-describedby",
                [...descriptions].join(" "),
              );
            }
          }
          setErrors(next);
          if (Object.keys(next).length) {
            event.preventDefault();
            fields.find((field) => next[field.id])?.focus();
            return;
          }
          onSubmit?.(event);
        }}
        onInput={(event) => {
          const target = event.target as HTMLInputElement;
          if (fieldErrors?.[target.name])
            setCorrections((previous) => ({
              source: fieldErrors,
              keys: [
                ...(previous.source === fieldErrors ? previous.keys : []),
                target.name,
              ],
            }));
          if (errors[target.id]) {
            target.removeAttribute("aria-invalid");
            const descriptions = (target.getAttribute("aria-describedby") || "")
              .split(" ")
              .filter((id) => id !== `${target.id}-error`);
            if (descriptions.length)
              target.setAttribute("aria-describedby", descriptions.join(" "));
            else target.removeAttribute("aria-describedby");
            setErrors((previous) => {
              const next = { ...previous };
              delete next[target.id];
              return next;
            });
          }
        }}
      >
        {children}
      </form>
    </ValidationContext.Provider>
  );
  return methods ? <FormProvider {...methods}>{formElement}</FormProvider> : formElement;
}
