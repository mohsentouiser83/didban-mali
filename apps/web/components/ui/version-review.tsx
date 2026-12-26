import type { ReactNode } from 'react';

import { Button } from './button';

export function VersionReview({ children, onAccept }: { children: ReactNode; onAccept: () => void }) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-control border border-border bg-surface p-3 text-sm leading-6 motion-surface" role="status">
      <p className="font-medium">نسخهٔ فعلی را بررسی کنید</p>
      {children}
      <Button variant="secondary" onClick={onAccept}>ادامهٔ ویرایش بر مبنای نسخهٔ فعلی</Button>
    </div>
  );
}
