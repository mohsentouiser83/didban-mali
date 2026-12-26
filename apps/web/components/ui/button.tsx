import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import type { ButtonHTMLAttributes, ComponentProps, ReactNode, Ref } from 'react';

import { cn } from '@/lib/cn';

export type ButtonVariant = 'primary' | 'secondary' | 'cancel' | 'soft' | 'destructive' | 'ghost';

// design.md: shared button variants, a 44 px target, and distinct
// hover, focus, pressed, busy, and disabled feedback.
// Render labels directly so hidden labels do not create an extra flex item and gap.
const base =
  'inline-flex min-h-11 min-w-11 select-none items-center justify-center gap-2 rounded-control px-4 text-sm font-medium ' +
  'motion-press disabled:cursor-not-allowed disabled:opacity-55 disabled:active:scale-100 ' +
  'aria-busy:cursor-progress';

const variants: Record<ButtonVariant, string> = {
  primary: 'bg-primary text-surface hover:bg-primary-hover',
  secondary: 'bg-primary-soft text-primary hover:bg-field-hover hover:text-primary-hover active:bg-field-focus',
  cancel: 'border border-primary bg-transparent text-foreground hover:text-primary active:text-primary-hover',
  soft: 'bg-primary-soft text-primary hover:bg-analytical-soft hover:text-primary-hover',
  destructive: 'border border-danger text-danger hover:bg-danger-soft',
  ghost: 'bg-transparent text-primary hover:bg-primary-soft',
};

export function buttonClasses(variant: ButtonVariant = 'primary', className?: string): string {
  return cn(base, variants[variant], className);
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  ref?: Ref<HTMLButtonElement>;
  variant?: ButtonVariant;
  busy?: boolean;
  busyLabel?: string;
  icon?: ReactNode;
};

export function Button({
  variant = 'primary',
  busy = false,
  busyLabel,
  icon,
  className,
  children,
  disabled,
  type = 'button',
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={buttonClasses(variant, className)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...props}
    >
      {busy ? <Spinner /> : icon}
      {busy && busyLabel ? busyLabel : children}
    </button>
  );
}

type ButtonLinkProps = ComponentProps<typeof Link> & { variant?: ButtonVariant; icon?: ReactNode };

export function ButtonLink({ variant = 'secondary', icon, className, children, ...props }: ButtonLinkProps) {
  return (
    <Link className={buttonClasses(variant, className)} {...props}>
      {icon}
      {children}
    </Link>
  );
}

function Spinner() {
  return (
    <span
      aria-hidden
      className="size-4 animate-spin rounded-full border-2 border-current border-e-transparent motion-reduce:animate-none"
    />
  );
}
