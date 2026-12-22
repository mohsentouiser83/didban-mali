import { BankIcon } from '@phosphor-icons/react/dist/csr/Bank';
import { CalendarDotsIcon } from '@phosphor-icons/react/dist/csr/CalendarDots';
import { ChartPieSliceIcon } from '@phosphor-icons/react/dist/csr/ChartPieSlice';
import { ClockCounterClockwiseIcon } from '@phosphor-icons/react/dist/csr/ClockCounterClockwise';
import { CurrencyCircleDollarIcon } from '@phosphor-icons/react/dist/csr/CurrencyCircleDollar';
import { FileTextIcon } from '@phosphor-icons/react/dist/csr/FileText';
import { FoldersIcon } from '@phosphor-icons/react/dist/csr/Folders';
import { IdentificationCardIcon } from '@phosphor-icons/react/dist/csr/IdentificationCard';
import { ListNumbersIcon } from '@phosphor-icons/react/dist/csr/ListNumbers';
import { MapPinIcon } from '@phosphor-icons/react/dist/csr/MapPin';
import { NotebookIcon } from '@phosphor-icons/react/dist/csr/Notebook';
import { PackageIcon } from '@phosphor-icons/react/dist/csr/Package';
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
import { PlugsConnectedIcon } from '@phosphor-icons/react/dist/csr/PlugsConnected';

export const settingsCategoryIcons = {
  accounting: CalculatorIcon,
  master_data: DatabaseIcon,
  analytical_dimensions: ChartBarIcon,
  files_sources: FolderOpenIcon,
  company: BuildingsIcon,
  users: UsersThreeIcon,
  connections: PlugsConnectedIcon,
};

// Use the same entry icon in the category overview and gear search results.
export const settingsEntryIcons: Partial<Record<string, typeof BuildingsIcon>> = {
  'messenger-connections': PlugsConnectedIcon,
  counterparty: UsersThreeIcon,
  'customer-credit': WalletIcon,
  pricing: CurrencyCircleDollarIcon,
  item: PackageIcon,
  warehouse: WarehouseIcon,
  bank_account: BankIcon,
  cash_box: WalletIcon,
  project: FoldersIcon,
  cost_center: ChartPieSliceIcon,
  sales_channel: StorefrontIcon,
  currencies: CurrencyCircleDollarIcon,
  periods: CalendarDotsIcon,
  'opening-balances': NotebookIcon,
  'chart-of-accounts': TreeStructureIcon,
  'account-roles': NotebookIcon,
  'company-profile': IdentificationCardIcon,
  numbering: ListNumbersIcon,
  'document-templates': FileTextIcon,
  'tax-units': MapPinIcon,
  members: UsersThreeIcon,
  'access-profiles': IdentificationCardIcon,
  branches: BuildingsIcon,
  'access-audit': ClockCounterClockwiseIcon,
};
