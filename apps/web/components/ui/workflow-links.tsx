import { ButtonLink } from './button';

export function WorkflowLinks({label, links}: {label: string; links: {href: string; label: string}[]}) {
  return <nav aria-label={label} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
    {links.map(link => <ButtonLink key={link.href} href={link.href} variant="secondary" className="min-h-16 justify-start bg-surface border border-border text-start">{link.label}</ButtonLink>)}
  </nav>;
}
