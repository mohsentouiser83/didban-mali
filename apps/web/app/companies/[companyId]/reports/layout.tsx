import type { ReactNode } from 'react';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function ReportsLayout({ children }: { children: ReactNode }) {
  return <RequirePermission module="reports" action="view">
    {children}
  </RequirePermission>;
}
