import { ChecksView } from '@/components/treasury/checks-view';
import { RequirePermission } from '@/components/workspace/require-permission';
export default function Page() {
  return <RequirePermission module="checks" alternativeModule="checkbooks" action="view"><ChecksView /></RequirePermission>;
}
