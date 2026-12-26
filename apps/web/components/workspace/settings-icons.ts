import { BankIcon } from '@solar-icons/react/bold-duotone/bank';
import { CalendarMarkIcon as CalendarDotsIcon } from '@solar-icons/react/bold-duotone/calendar-mark';
import { PieChart2Icon as ChartPieSliceIcon } from '@solar-icons/react/bold-duotone/pie-chart-2';
import { HistoryIcon as ClockCounterClockwiseIcon } from '@solar-icons/react/bold-duotone/history';
import { CardIcon as CreditCardIcon } from '@solar-icons/react/bold-duotone/card';
import { DollarMinimalisticIcon as CurrencyCircleDollarIcon } from '@solar-icons/react/bold-duotone/dollar-minimalistic';
import { DocumentTextIcon as FileTextIcon } from '@solar-icons/react/bold-duotone/document-text';
import { FoldersIcon } from '@solar-icons/react/bold-duotone/folders';
import { CardholderIcon as IdentificationCardIcon } from '@solar-icons/react/bold-duotone/cardholder';
import { ListOrderedIcon as ListNumbersIcon } from '@solar-icons/react/linear/list-ordered';
import { BanknoteIcon as MoneyIcon } from '@solar-icons/react/bold-duotone/banknote';
import { MapPointIcon as MapPinIcon } from '@solar-icons/react/bold-duotone/map-point';
import { BoxIcon as PackageIcon } from '@solar-icons/react/bold-duotone/box';
import { RulerIcon } from '@solar-icons/react/bold-duotone/ruler';
import { ShopIcon as StorefrontIcon } from '@solar-icons/react/bold-duotone/shop';
import { StructureIcon as TreeStructureIcon } from '@solar-icons/react/bold-duotone/structure';
import { UsersGroupRoundedIcon as UsersThreeIcon } from '@solar-icons/react/bold-duotone/users-group-rounded';
import { WalletMoneyIcon as WalletIcon } from '@solar-icons/react/bold-duotone/wallet-money';
import { BoxMinimalisticIcon as WarehouseIcon } from '@solar-icons/react/bold-duotone/box-minimalistic';
import { BuildingsIcon } from '@solar-icons/react/bold-duotone/buildings';
import { CalculatorIcon } from '@solar-icons/react/bold-duotone/calculator';
import { Chart2Icon as ChartBarIcon } from '@solar-icons/react/bold-duotone/chart-2';
import { DatabaseIcon } from '@solar-icons/react/bold-duotone/database';
import { FolderOpenIcon } from '@solar-icons/react/bold-duotone/folder-open';

export const settingsCategoryIcons = {
  accounting: CalculatorIcon,
  master_data: DatabaseIcon,
  analytical_dimensions: ChartBarIcon,
  files_sources: FolderOpenIcon,
  company: BuildingsIcon,
  users: UsersThreeIcon,
};

// Use the same entry icon in the category overview and gear search results.
export const settingsEntryIcons: Partial<Record<string, typeof BuildingsIcon>> = {
  counterparty: UsersThreeIcon,
  item: PackageIcon,
  units: RulerIcon,
  warehouse: WarehouseIcon,
  'asset-categories': BuildingsIcon,
  bank_account: BankIcon,
  checkbooks: MoneyIcon,
  'payment-channels': CreditCardIcon,
  cash_box: WalletIcon,
  project: FoldersIcon,
  cost_center: ChartPieSliceIcon,
  sales_channel: StorefrontIcon,
  currencies: CurrencyCircleDollarIcon,
  periods: CalendarDotsIcon,
  'chart-of-accounts': TreeStructureIcon,
  'company-profile': IdentificationCardIcon,
  numbering: ListNumbersIcon,
  'document-templates': FileTextIcon,
  'tax-units': MapPinIcon,
  members: UsersThreeIcon,
  'access-profiles': IdentificationCardIcon,
  branches: BuildingsIcon,
  'system-logs': ClockCounterClockwiseIcon,
};
