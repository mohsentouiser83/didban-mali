import type { ReactNode } from 'react';

// design.md: 24 px / 600 page title; the primary
// action sits opposite the title.
export function PageHeader({ icon, title, description, actions, inlineActions = false }: {
  icon: ReactNode;
  title: string;
  description?: string;
  actions?: ReactNode;
  inlineActions?: boolean;
}) {
  return (
    <header className={inlineActions ? 'flex items-center justify-between gap-2 sm:gap-4' : 'flex flex-wrap items-start justify-between gap-4'}>
      <div className={inlineActions ? 'min-w-0 flex-1' : 'min-w-0'}>
        <h1 className="flex items-center gap-2 text-2xl font-semibold leading-snug text-foreground">
          <span aria-hidden className="text-primary">
            {icon}
          </span>
          {title}
        </h1>
        {description ? <p className="mt-1 text-sm text-muted">{description}</p> : null}
      </div>
      {actions ? <div className={inlineActions ? 'flex shrink-0 gap-2 motion-surface' : 'flex min-w-0 max-w-full flex-wrap gap-2 motion-surface'}>{actions}</div> : null}
    </header>
  );
}
