import { FileSearchIcon } from '@phosphor-icons/react/dist/ssr/FileMagnifyingGlass';

import { ButtonLink } from '@/components/ui/button';
import { Panel } from '@/components/ui/panel';

export default function NotFound() {
  return (
    <main className="mx-auto max-w-xl px-4 py-12">
      <Panel className="flex flex-col items-center gap-4 text-center">
        <FileSearchIcon aria-hidden size={40} weight="duotone" className="text-primary" />
        <h1 className="text-xl font-medium">صفحه پیدا نشد</h1>
        <ButtonLink href="/">بازگشت به فهرست شرکت‌ها</ButtonLink>
      </Panel>
    </main>
  );
}
