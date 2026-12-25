import { CheckbooksView } from '@/components/treasury/checkbooks-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return (
    <RequirePermission module="checkbooks" action="view">
      <CheckbooksView />
    </RequirePermission>
  );
}
