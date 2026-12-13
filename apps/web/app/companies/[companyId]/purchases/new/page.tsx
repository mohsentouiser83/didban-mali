import { OrderEditorView } from '@/components/trade/order-editor-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="purchasing" action="create"><OrderEditorView kind="purchase" /></RequirePermission>;
}
