import { OrderEditorView } from '@/components/trade/order-editor-view';
import { RequirePermission } from '@/components/workspace/require-permission';

export default function Page() {
  return <RequirePermission module="sales" action="create"><OrderEditorView kind="sale" /></RequirePermission>;
}
