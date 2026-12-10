import { AccountingView } from "@/components/workspace/accounting-view";
import { JournalCreateView } from "@/components/workspace/journal-create-view";
import { AccountsView } from "@/components/workspace/accounts-view";
import { CollectionFollowupsView } from "@/components/workspace/collection-followups-view";
import { ProfileView } from "@/components/workspace/profile-view";
import { PeopleView } from "@/components/workspace/people-view";
import {
  CashflowView,
  DashboardView,
  ForecastView,
  InvoicesView,
  MoadianView,
} from "@/components/workspace/financial-views";
import {
  AssistantView,
  PlansView,
  ReportsView,
  SettlementsView,
  SourcesView,
} from "@/components/workspace/operations-views";
import {
  CompanyView,
  MembersView,
  PeriodsView,
  RolesView,
} from "@/components/workspace/settings-views";
import { ProcessingReportView } from "@/components/workspace/processing-report-view";
import { ReconciliationView } from "@/components/workspace/reconciliation-view";
import { NumberingSystemView } from "@/components/workspace/numbering-system-view";
import { InventoryUnitsView } from "@/components/workspace/inventory-units-view";
import { TreasuryAccountsView } from "@/components/workspace/treasury-accounts-view";
import { TreasuryChequebooksView } from "@/components/workspace/treasury-chequebooks-view";
import { SettingsOverviewView } from "@/components/workspace/settings-overview-view";
import { CounterpartiesView } from "@/components/workspace/commercial/counterparties-view";
import { CommercialTemplatesView } from "@/components/workspace/commercial/commercial-templates-view";
import { JournalTemplatesView } from "@/components/workspace/journal-templates-view";
import { PayrollRatesView } from "@/components/workspace/payroll-rates-view";
import { PurchaseInvoiceCreateView, SalesInvoiceCreateView } from "@/components/workspace/commercial/sales-invoice-create-view";
import { ProformaCreateView } from "@/components/workspace/commercial/proforma-create-view";
import { ProformasView } from "@/components/workspace/commercial/proformas-view";
import { SettlementCreateView } from "@/components/workspace/settlement-create-view";
import { notFound, redirect } from "next/navigation";
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ path?: string[] }>;
  searchParams: Promise<{ operation?: string | string[]; review_draft?: string | string[]; party_id?: string | string[]; reference?: string | string[]; bank_account?: string | string[] }>;
}) {
  const { path = [] } = await params;
  const resolvedSearchParams = await searchParams;
  const route = path.join("/");
  if (route === "sources") redirect("/settings/documents");
  if (route === "settings/connections") redirect("/settings/profile");
  if (route === "settings/connections/documents") redirect("/settings/documents#bot-documents");
  if (["tax", "insurance"].includes(route))
    redirect("/employee-reports");
  if (route === "employees")
    redirect("/payroll/employees");
  if (route === "settings/personnel") redirect("/payroll/employees");
  if (route === "notifications")
    redirect("/");
  if (route === "chat")
    redirect("/assistant");
  if (path.length === 3 && path[0] === "reports" && path[1] === "processing")
    return <ProcessingReportView id={path[2]} />;
  if (route === "receivables" || route === "payables") {
    const { operation, party_id: partyId, reference } = resolvedSearchParams;
    return (
      <InvoicesView
        direction={route === "receivables" ? "sales" : "purchases"}
        operationId={typeof operation === "string" ? operation : undefined}
        partyId={typeof partyId === "string" ? partyId : undefined}
        initialReference={typeof reference === "string" ? reference : undefined}
      />
    );
  }
  if (route === "accounting") {
    const { review_draft: draft } = resolvedSearchParams;
    return <AccountingView reviewDraftId={typeof draft === "string" && /^[0-9a-f-]{36}$/i.test(draft) ? draft : undefined} />;
  }
  const initialPartyId = typeof resolvedSearchParams.party_id === "string" ? resolvedSearchParams.party_id : undefined;
  const initialBankAccount = typeof resolvedSearchParams.bank_account === "string" ? resolvedSearchParams.bank_account : undefined;
  const routeRenderers: Record<string, () => React.ReactNode> = {
    "": () => <DashboardView />,
    "settings/accounts": () => <AccountsView />,
    "settings/treasury": () => <TreasuryAccountsView />,
    "settings/chequebooks": () => <TreasuryChequebooksView />,
    reconciliation: () => <ReconciliationView initialTab="bank" initialBankAccount={initialBankAccount} />,
    "reconciliation/bank": () => <ReconciliationView initialTab="bank" initialBankAccount={initialBankAccount} />,
    "reconciliation/counterparties": () => (
      <ReconciliationView initialTab="counterparty" initialPartyId={initialPartyId} />
    ),
    "reconciliation/counterparty": () => (
      <ReconciliationView initialTab="counterparty" initialPartyId={initialPartyId} />
    ),
    "reconciliation/moadian": () => redirect("/moadian"),
    "accounting/new": () => <JournalCreateView />,
    "receivables/new": () => <SalesInvoiceCreateView />,
    "payables/new": () => <PurchaseInvoiceCreateView />,
    "receivables/followups": () => <CollectionFollowupsView />,
    cashflow: () => <CashflowView />,
    "cashflow/forecast": () => <ForecastView />,
    moadian: () => <MoadianView />,
    settlements: () => <SettlementsView />,
    "settlements/new": () => <SettlementCreateView />,
    "settlements/plans": () => <PlansView />,
    reports: () => <ReportsView />,
    "settings/profile": () => <ProfileView />,
    profile: () => <ProfileView />,
    employees: () => <PeopleView kind="employees" />,
    "employee-reports": () => <PeopleView kind="employee-reports" />,
    settings: () => <SettingsOverviewView />,
    "settings/company-access": () => (
      <SettingsOverviewView categoryKey="company-access" />
    ),
    "settings/documents": () => <SourcesView />,
    "commercial/counterparties": () => <CounterpartiesView />,
    "commercial/proformas": () => <ProformasView />,
    "commercial/proformas/new": () => <ProformaCreateView />,
    "settings/accounting": () => (
      <SettingsOverviewView categoryKey="accounting" />
    ),
    "settings/numbering": () => <NumberingSystemView />,
    "settings/commercial-templates": () => <CommercialTemplatesView />,
    "settings/journal-templates": () => <JournalTemplatesView />,
    "settings/inventory-units": () => <InventoryUnitsView />,
    "settings/periods": () => <PeriodsView />,
    "settings/payroll-rates": () => <PayrollRatesView />,
    "settings/roles": () => <RolesView />,
    "settings/company": () => <CompanyView />,
    "settings/members": () => <MembersView />,
    assistant: () => <AssistantView />,
  };
  const renderer = routeRenderers[route];
  if (!renderer) notFound();
  return renderer();
}
