import { NavigationLink as Link } from '@/components/ui/navigation-motion';
import type { ButtonHTMLAttributes, ComponentProps } from 'react';
import { cn } from '@/lib/cn';

// A linked field is part of the row's data, while operations belong in RowActions.
const dataLinkClass = 'inline-flex min-h-11 items-center gap-1 text-start font-medium text-primary underline-offset-2 hover:underline motion-press focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-55 disabled:active:scale-100';

export function TableDataLink({ className, ...props }: ComponentProps<typeof Link>) {
  return <Link className={cn(dataLinkClass, className)} {...props} />;
}

export function TableDataButton({ className, ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" className={cn(dataLinkClass, className)} {...props} />;
}
