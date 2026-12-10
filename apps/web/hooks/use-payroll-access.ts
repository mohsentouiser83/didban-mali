"use client";

import { ApiError } from "@/lib/api";
import type { AccountingCapabilities } from "@/lib/accounting";
import { moduleAllows } from "@/lib/module-access";
import { useResource } from "./use-resource";
import type { useWorkspace } from "./workspace";

const denied = new ApiError(
  403,
  "مجوز مشاهده یا مدیریت اطلاعات حقوق و دستمزد را ندارید.",
  "payroll_access_required",
);

export function usePayrollAccess(workspace: ReturnType<typeof useWorkspace>) {
  const capabilities = useResource<AccountingCapabilities>(
    workspace.companyPath("accounting/capabilities"),
  );
  const company = workspace.company;
  const viewOverride = company?.module_access?.payroll?.view;
  const canView =
    viewOverride === false
      ? false
      : viewOverride === true || capabilities.data?.can_view_payroll === true;
  const basePrepare = capabilities.data?.can_prepare === true;

  return {
    canView,
    canPrepare: canView && moduleAllows(company, "payroll", "create", basePrepare),
    canCreate: canView && moduleAllows(company, "payroll", "create", basePrepare),
    canEdit: canView && moduleAllows(company, "payroll", "edit", basePrepare),
    canDelete: canView && moduleAllows(company, "payroll", "delete", basePrepare),
    canManageRates: canView && capabilities.data?.can_manage_payroll_rates === true,
    loading: capabilities.loading,
    error: capabilities.error ?? (capabilities.data && !canView ? denied : undefined),
    refresh: capabilities.refresh,
  };
}
