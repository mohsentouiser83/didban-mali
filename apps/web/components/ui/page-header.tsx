import type { ReactNode } from 'react';

// design.md: 24 px topic icon beside the 24 px / 500 page title; the primary
// action sits opposite the title.
export function PageHeader({ icon, title, description, actions }: {
  icon: ReactNode;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h1 className="flex items-center gap-2 text-2xl font-medium leading-snug text-foreground">
          <span aria-hidden className="text-primary">
            {icon}
          </span>
          {title}
        </h1>
        {description ? <p className="mt-1 text-sm text-muted">{description}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap gap-2">{actions}</div> : null}
    </header>
  );
}
