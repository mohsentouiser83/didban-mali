import { BankIcon } from '@phosphor-icons/react/dist/csr/Bank';
import { CalendarDotsIcon } from '@phosphor-icons/react/dist/csr/CalendarDots';
import { ChartPieSliceIcon } from '@phosphor-icons/react/dist/csr/ChartPieSlice';
import { ClockCounterClockwiseIcon } from '@phosphor-icons/react/dist/csr/ClockCounterClockwise';
import { CreditCardIcon } from '@phosphor-icons/react/dist/csr/CreditCard';
import { CurrencyCircleDollarIcon } from '@phosphor-icons/react/dist/csr/CurrencyCircleDollar';
import { FileTextIcon } from '@phosphor-icons/react/dist/csr/FileText';
import { FoldersIcon } from '@phosphor-icons/react/dist/csr/Folders';
import { IdentificationCardIcon } from '@phosphor-icons/react/dist/csr/IdentificationCard';
import { ListNumbersIcon } from '@phosphor-icons/react/dist/csr/ListNumbers';
import { MoneyIcon } from '@phosphor-icons/react/dist/csr/Money';
import { MapPinIcon } from '@phosphor-icons/react/dist/csr/MapPin';
import { PackageIcon } from '@phosphor-icons/react/dist/csr/Package';
import { RulerIcon } from '@phosphor-icons/react/dist/csr/Ruler';
import { StorefrontIcon } from '@phosphor-icons/react/dist/csr/Storefront';
import { TreeStructureIcon } from '@phosphor-icons/react/dist/csr/TreeStructure';
import { UsersThreeIcon } from '@phosphor-icons/react/dist/csr/UsersThree';
import { WalletIcon } from '@phosphor-icons/react/dist/csr/Wallet';
import { WarehouseIcon } from '@phosphor-icons/react/dist/csr/Warehouse';
import { BuildingsIcon } from '@phosphor-icons/react/dist/csr/Buildings';
import { CalculatorIcon } from '@phosphor-icons/react/dist/csr/Calculator';
import { ChartBarIcon } from '@phosphor-icons/react/dist/csr/ChartBar';
import { DatabaseIcon } from '@phosphor-icons/react/dist/csr/Database';
import { FolderOpenIcon } from '@phosphor-icons/react/dist/csr/FolderOpen';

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
