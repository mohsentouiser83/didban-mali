import { PriceManagementView } from '@/components/trade/price-management';
import { RequirePermission } from '@/components/workspace/require-permission';

export const metadata = { title: 'قیمت‌گذاری' };

export default function Page() {
  return <RequirePermission module="sales" action="view"><RequirePermission module="items" action="view"><PriceManagementView /></RequirePermission></RequirePermission>;
}
