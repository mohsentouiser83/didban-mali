"use client";

import { useMemo, useState } from "react";
import type {
  EmployeeSettlementResponse,
  InsuranceDiskResponse,
  PayrollRun,
  PayrollShiftType,
  PayrollSlip,
  ReversePayrollResponse,
  TaxDiskResponse,
} from "@/lib/api";
import { tehranToday } from "@/lib/native-invoices";
import { isAccountPostable } from "@/lib/account-catalogue";
import { useAccountOptions } from "./use-accounting";
import { useCommand } from "./use-command";
import { useResource } from "./use-resource";
import { useWorkspace } from "./workspace";
import { usePayrollAccess } from "./use-payroll-access";

function payrollForm(calculationDate: string) {
  const parts = new Intl.DateTimeFormat("en-US-u-ca-persian", {
    timeZone: "UTC", year: "numeric", month: "numeric",
  }).formatToParts(new Date(calculationDate + "T12:00:00Z"));
  return {
    title: "",
    year: Number(parts.find((part) => part.type === "year")?.value),
    month: Number(parts.find((part) => part.type === "month")?.value),
    calculation_date: calculationDate,
  };
}

export function usePayrollDashboard() {
  const workspace = useWorkspace();
  const access = usePayrollAccess(workspace);
  const command = useCommand();

  const periodQuery = workspace.periodId ? `?period_id=${encodeURIComponent(workspace.periodId)}` : "";
  const runsResource = useResource<{ items: PayrollRun[]; total: number }>(
    access.canView ? workspace.companyPath("payroll/runs" + periodQuery) : null,
  );

  const runs = useMemo(() => runsResource.data?.items || [], [runsResource.data]);
  const [selectedRunIdState, setSelectedRunId] = useState<string | null>(null);
  const selectedRunId = runs.find((run) => run.id === selectedRunIdState)?.id ?? runs[0]?.id ?? null;

  const runResource = useResource<PayrollRun>(
    access.canView && selectedRunId ? workspace.companyPath(`payroll/runs/${selectedRunId}`) : null,
  );

  const [createOpen, setCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState(() => payrollForm(tehranToday()));
  function openCreateRun() {
    if (!access.canPrepare) return;
    const today = tehranToday();
    const period = workspace.periods.find((item) => item.id === workspace.periodId);
    if (!period) return;
    const calculationDate = today < period.start ? period.start : today > period.end ? period.end : today;
    setCreateForm(payrollForm(calculationDate));
    command.clearError();
    setCreateOpen(true);
  }

  const [draftRunId, setDraftRunId] = useState<string | null>(null);
  const [draftAccounts, setDraftAccounts] = useState<Record<string, string>>({});
  const draftOpen = draftRunId !== null && draftRunId === selectedRunId;
  const [paymentDraftRunId, setPaymentDraftRunId] = useState<string | null>(null);
  const paymentDraftOpen = paymentDraftRunId !== null && paymentDraftRunId === selectedRunId;
  const [paymentForm, setPaymentForm] = useState({
    date: tehranToday(),
    bank_account_id: "",
    payroll_payable_account_id: "",
    description: "",
  });
  const [accrualRunId, setAccrualRunId] = useState<string | null>(null);
  const accounts = useAccountOptions(
    draftOpen || paymentDraftOpen || accrualRunId !== null ? workspace.company?.id ?? "" : "",
  );
  const selectedRun = runResource.data;
  const roles = [
    { key: "salary_expense", side: "debit" as const, label: "ناخالص حقوق (بدهکار)", required: Number(selectedRun?.total_gross) > 0 },
    { key: "employer_insurance_expense", side: "debit" as const, label: "بیمه سهم کارفرما (بدهکار)", required: Number(selectedRun?.total_employer_insurance) > 0 },
    { key: "payroll_tax_payable", side: "credit" as const, label: "مالیات حقوق (بستانکار)", required: Number(selectedRun?.total_tax) > 0 },
    { key: "other_deductions_payable", side: "credit" as const, label: "سایر کسورات (بستانکار)", required: Number(selectedRun?.total_other_deductions) > 0 },
    { key: "insurance_payable", side: "credit" as const, label: "بیمه پرداختنی (بستانکار)", required: Number(selectedRun?.total_employee_insurance) > 0 || Number(selectedRun?.total_employer_insurance) > 0 },
    { key: "payroll_payable", side: "credit" as const, label: "خالص حقوق / حقوق پرداختنی (بستانکار)", required: Number(selectedRun?.total_net) > 0 },
  ].filter((role) => role.required);
  const canCreateDraft = roles.length > 0 && roles.every((role) => draftAccounts[role.key]);
  function openDraft() {
    if (!access.canPrepare) return;
    setDraftAccounts({});
    command.clearError();
    setDraftRunId(selectedRunId);
  }
  function closeDraft() {
    setDraftRunId(null);
    command.clearError();
  }

  // Edit Timesheet Modal
  const [editingSlip, setEditingSlip] = useState<PayrollSlip | null>(null);
  const [slipForm, setSlipForm] = useState<{
    work_days: string;
    work_hours: string;
    overtime_hours: string;
    night_work_hours: string;
    holiday_work_hours: string;
    absence_hours: string;
    shift_type: PayrollShiftType;
    advance_payment: string;
    loan_installment: string;
    other_deductions: string;
    bonus_amount: string;
  }>({
    work_days: "30",
    work_hours: "0",
    overtime_hours: "0",
    night_work_hours: "0",
    holiday_work_hours: "0",
    absence_hours: "0",
    shift_type: "none",
    advance_payment: "0",
    loan_installment: "0",
    other_deductions: "0",
    bonus_amount: "0",
  });

  // Selected slip for payslip modal / print
  const [viewingSlip, setViewingSlip] = useState<PayrollSlip | null>(null);

  const openEditSlip = (slip: PayrollSlip) => {
    if (!access.canPrepare) return;
    setEditingSlip(slip);
    setSlipForm({
      work_days: slip.work_days || "30",
      work_hours: slip.work_hours || "0",
      overtime_hours: slip.overtime_hours || "0",
      night_work_hours: slip.night_work_hours || "0",
      holiday_work_hours: slip.holiday_work_hours || "0",
      absence_hours: slip.absence_hours || "0",
      shift_type: slip.shift_type || "none",
      advance_payment: slip.advance_payment || "0",
      loan_installment: slip.loan_installment || "0",
      other_deductions: slip.other_deductions || "0",
      bonus_amount: slip.bonus_amount || "0",
    });
  };

  const closeEditSlip = () => {
    setEditingSlip(null);
  };

  const handleCreateRun = async () => {
    if (!access.canPrepare || !workspace.company || !workspace.periodId) return;
    const payload = {
      period_id: workspace.periodId,
      title: createForm.title || `لیست حقوق ماه ${createForm.month} سال ${createForm.year}`,
      year: Number(createForm.year),
      month: Number(createForm.month),
      calculation_date: createForm.calculation_date,
    };
    await command.run<PayrollRun>(
      `/companies/${workspace.company.id}/payroll/runs`,
      {
        method: "POST",
        body: payload,
      },
      (created) => {
        runsResource.refresh();
        if (created?.id) setSelectedRunId(created.id);
        setCreateOpen(false);
      },
      "لیست حقوق جدید با موفقیت ایجاد و فیش‌ها محاسبه شدند.",
    );
  };

  const handleSaveSlipTimesheet = async () => {
    if (!access.canPrepare || !workspace.company || !selectedRunId || !editingSlip) return;
    await command.run(
      `/companies/${workspace.company.id}/payroll/runs/${selectedRunId}/slips/${editingSlip.id}`,
      {
        method: "PATCH",
        body: slipForm,
      },
      () => {
        runResource.refresh();
        runsResource.refresh();
        closeEditSlip();
      },
      "کارکرد ماهانه کارمند به‌روز و فیش مجدداً محاسبه شد.",
    );
  };

  // Insurance & Tax Diskettes
  const [insuranceDiskOpen, setInsuranceDiskOpen] = useState(false);
  const insuranceDiskResource = useResource<InsuranceDiskResponse>(
    access.canView && insuranceDiskOpen && selectedRunId
      ? workspace.companyPath(`payroll/runs/${selectedRunId}/insurance-disk`)
      : null,
  );

  const [taxDiskOpen, setTaxDiskOpen] = useState(false);
  const taxDiskResource = useResource<TaxDiskResponse>(
    access.canView && taxDiskOpen && selectedRunId
      ? workspace.companyPath(`payroll/runs/${selectedRunId}/tax-disk`)
      : null,
  );

  // Settlement (Eydi, Sanavat, Leave)
  const [settlementEmployeeId, setSettlementEmployeeId] = useState<string | null>(null);
  const settlementResource = useResource<EmployeeSettlementResponse>(
    access.canView && settlementEmployeeId
      ? workspace.companyPath(`employees/${settlementEmployeeId}/settlement`)
      : null,
  );

  // Reverse Payroll Calculator
  const [reverseOpen, setReverseOpen] = useState(false);
  const [reverseForm, setReverseForm] = useState(() => ({
    target_amount: "",
    target_mode: "net" as "net" | "gross",
    decomposition_mode: "custom_allowances" as "custom_allowances" | "base_salary",
    year: String(payrollForm(tehranToday()).year),
    month: "1",
    work_days: "30",
    overtime_hours: "0",
    marital_status: "single" as "single" | "married",
    children_count: "0",
    is_insured: true,
    is_taxable: true,
  }));
  const [reverseResult, setReverseResult] = useState<ReversePayrollResponse | null>(null);

  const [arrearsSlip, setArrearsSlip] = useState<PayrollSlip | null>(null);

  const [accrualForm, setAccrualForm] = useState({
    date: "",
    settlement_expense_account_id: "",
    benefits_provision_account_id: "",
    include_leave: false,
  });
  const accrualPreviewPath =
    accrualRunId && workspace.company
      ? `/companies/${workspace.company.id}/payroll/runs/${accrualRunId}/accrual?include_leave=${accrualForm.include_leave}`
      : null;
  const accrualPreview = useResource<{
    total: string;
    totals: { eydi: string; sanavat: string; leave: string };
    items: { employee_id: string; name: string; eydi: string; sanavat: string; leave: string; total: string }[];
  }>(accrualPreviewPath);
  function openAccrualDraft() {
    if (!selectedRun) return;
    setAccrualForm((form) => ({ ...form, date: selectedRun.calculation_date }));
    command.clearError();
    setAccrualRunId(selectedRunId);
  }
  function closeAccrualDraft() {
    setAccrualRunId(null);
    command.clearError();
  }
  const canCreateAccrualDraft =
    !!accrualForm.date && !!accrualForm.settlement_expense_account_id && !!accrualForm.benefits_provision_account_id;
  const handleCreateAccrualDraft = async () => {
    if (!access.canPrepare || !workspace.company || !accrualRunId || !canCreateAccrualDraft) return;
    await command.run(
      `/companies/${workspace.company.id}/payroll/runs/${accrualRunId}/accrual-draft`,
      { method: "POST", body: accrualForm },
      () => {
        closeAccrualDraft();
        runResource.refresh();
      },
      "پیشنویس سند ذخیره عیدی و سنوات ایجاد شد و به اسناد حسابداری ارسال گردید.",
    );
  };

  function downloadRunFile(path: string) {
    if (!workspace.company || !selectedRunId) return;
    const link = document.createElement("a");
    link.href = `/api/v1/companies/${workspace.company.id}/payroll/runs/${selectedRunId}/${path}`;
    link.download = "";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  }

  function openReverseCalculator() {
    command.clearError();
    const activePeriod = workspace.periods.find((item) => item.id === workspace.periodId);
    const periodYear = activePeriod ? String(payrollForm(activePeriod.start).year) : String(payrollForm(tehranToday()).year);
    setReverseForm((curr) => ({ ...curr, year: periodYear }));
    setReverseOpen(true);
  }

  async function handleReverseCalculate(e: React.FormEvent) {
    e.preventDefault();
    if (!workspace.company) return;
    const res = await command.run<ReversePayrollResponse>(
      `/companies/${workspace.company.id}/payroll/reverse-calculate`,
      {
        body: {
          target_amount: reverseForm.target_amount || "0",
          target_mode: reverseForm.target_mode,
          decomposition_mode: reverseForm.decomposition_mode,
          year: Number(reverseForm.year) || 1403,
          month: Number(reverseForm.month) || 1,
          work_days: reverseForm.work_days || "30",
          overtime_hours: reverseForm.overtime_hours || "0",
          marital_status: reverseForm.marital_status,
          children_count: Number(reverseForm.children_count) || 0,
          is_insured: reverseForm.is_insured,
          is_taxable: reverseForm.is_taxable,
          period_id: workspace.periodId || undefined,
        },
      },
    );
    if (res) {
      setReverseResult(res);
    }
  }

  // Batch Monthly Attendance / Timesheet
  const [attendanceOpen, setAttendanceOpen] = useState(false);
  const [batchAttendance, setBatchAttendance] = useState<
    Array<{
      employee_id: string;
      employee_code?: string;
      employee_name?: string;
      work_days: string;
      work_hours: string;
      overtime_hours: string;
      absence_days: string;
      bonus_amount: string;
      advance_payment: string;
    }>
  >([]);

  function openAttendance() {
    if (!access.canPrepare || !selectedRun?.slips) return;
    setBatchAttendance(
      selectedRun.slips.map((s) => ({
        employee_id: s.employee_id,
        employee_code: s.employee_code,
        employee_name: s.employee_name,
        work_days: s.work_days || "30",
        work_hours: s.work_hours || "0",
        overtime_hours: s.overtime_hours || "0",
        absence_days: s.absence_days || "0",
        bonus_amount: s.bonus_amount || "0",
        advance_payment: s.advance_payment || "0",
      })),
    );
    setAttendanceOpen(true);
  }

  const handleSaveBatchAttendance = async () => {
    if (!access.canPrepare || !workspace.company || !selectedRunId) return;
    await command.run(
      `/companies/${workspace.company.id}/payroll/runs/${selectedRunId}/slips/batch`,
      {
        method: "POST",
        body: {
          slips: batchAttendance.map((item) => ({
            employee_id: item.employee_id,
            work_days: item.work_days,
            work_hours: item.work_hours,
            overtime_hours: item.overtime_hours,
            absence_days: item.absence_days,
            bonus_amount: item.bonus_amount,
            advance_payment: item.advance_payment,
          })),
        },
      },
      () => {
        runResource.refresh();
        runsResource.refresh();
        setAttendanceOpen(false);
      },
      "کارکرد ماهانه پرسنل با موفقیت ثبت و فیش‌ها باز‌محاسبه شدند.",
    );
  };

  const handleCreateDraft = async () => {
    if (!access.canPrepare || !workspace.company || !selectedRunId || !selectedRun || !canCreateDraft) return;
    await command.run(
      `/companies/${workspace.company.id}/payroll/runs/${selectedRunId}/create-draft`,
      {
        method: "POST",
        body: { expected_version: selectedRun.version, accounts: draftAccounts },
      },
      () => {
        closeDraft();
        runResource.refresh();
        runsResource.refresh();
      },
      "پیش‌نویس سند دوبل شناسایی حقوق ایجاد شد و به دفتر حسابداری ارسال گردید.",
    );
  };

  function openPaymentDraft() {
    if (!access.canPrepare || !selectedRun) return;
    setPaymentForm({
      date: selectedRun.calculation_date || tehranToday(),
      bank_account_id: "",
      payroll_payable_account_id: "",
      description: `پرداخت حقوق ${selectedRun.title}`,
    });
    command.clearError();
    setPaymentDraftRunId(selectedRunId);
  }
  function closePaymentDraft() {
    setPaymentDraftRunId(null);
    command.clearError();
  }
  const canCreatePaymentDraft =
    !!paymentForm.date && !!paymentForm.bank_account_id && !!paymentForm.payroll_payable_account_id;
  const handleCreatePaymentDraft = async () => {
    if (!access.canPrepare || !workspace.company || !selectedRunId || !selectedRun || !canCreatePaymentDraft) return;
    await command.run(
      `/companies/${workspace.company.id}/payroll/runs/${selectedRunId}/payment-draft`,
      {
        method: "POST",
        body: {
          date: paymentForm.date,
          bank_account_id: paymentForm.bank_account_id,
          payroll_payable_account_id: paymentForm.payroll_payable_account_id,
          description: paymentForm.description.trim() || null,
          expected_version: selectedRun.version,
        },
      },
      () => {
        closePaymentDraft();
        runResource.refresh();
        runsResource.refresh();
      },
      "پیش‌نویس سند پرداخت حقوق ایجاد شد و به اسناد حسابداری ارسال گردید.",
    );
  };

  return {
    workspace,
    command,
    canPrepare: access.canPrepare,
    runs,
    selectedRunId,
    setSelectedRunId,
    selectedRun,
    loading: access.loading || runsResource.loading,
    error: access.error ?? runsResource.error,
    runLoading: runResource.loading && !!selectedRunId,
    createOpen,
    setCreateOpen,
    openCreateRun,
    createForm,
    setCreateForm,
    handleCreateRun,
    editingSlip,
    slipForm,
    setSlipForm,
    openEditSlip,
    closeEditSlip,
    handleSaveSlipTimesheet,
    handleCreateDraft,
    openDraft,
    closeDraft,
    draftOpen,
    draftAccounts,
    paymentDraftOpen,
    openPaymentDraft,
    closePaymentDraft,
    paymentForm,
    setPaymentForm,
    canCreatePaymentDraft,
    handleCreatePaymentDraft,
    setDraftAccount: (key: string, value: string) => setDraftAccounts((current) => ({ ...current, [key]: value })),
    roles,
    canCreateDraft,
    accountOptions: accounts.items.filter((account) => isAccountPostable(account)).map((account) => ({
      value: account.id, label: `${account.code} · ${account.name}`,
    })),
    accountsLoading: accounts.loading,
    accountsError: accounts.error?.message,
    viewingSlip,
    setViewingSlip,
    // Insurance Diskette
    insuranceDiskOpen,
    setInsuranceDiskOpen,
    insuranceDiskData: insuranceDiskResource.data,
    insuranceDiskLoading: insuranceDiskResource.loading,
    // Tax Diskette
    taxDiskOpen,
    setTaxDiskOpen,
    taxDiskData: taxDiskResource.data,
    taxDiskLoading: taxDiskResource.loading,
    // Attendance Batch
    attendanceOpen,
    setAttendanceOpen,
    openAttendance,
    batchAttendance,
    setBatchAttendance,
    handleSaveBatchAttendance,
    // Settlement
    settlementEmployeeId,
    setSettlementEmployeeId,
    settlementData: settlementResource.data,
    settlementLoading: settlementResource.loading,
    // Reverse Calculator
    reverseOpen,
    setReverseOpen,
    openReverseCalculator,
    downloadRunFile,
    arrearsSlip,
    setArrearsSlip,
    refreshRun: () => {
      runResource.refresh();
      runsResource.refresh();
    },
    accrualOpen: accrualRunId !== null,
    accrualForm,
    setAccrualForm,
    accrualPreview,
    openAccrualDraft,
    closeAccrualDraft,
    canCreateAccrualDraft,
    handleCreateAccrualDraft,
    reverseForm,
    setReverseForm,
    reverseResult,
    handleReverseCalculate,
    refresh: () => {
      access.refresh();
      runsResource.refresh();
      runResource.refresh();
    },
  };
}
