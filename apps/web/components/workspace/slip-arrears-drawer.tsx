"use client";

import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/content-states";
import { Drawer } from "@/components/ui/drawer";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCommand } from "@/hooks/use-command";
import { useResource } from "@/hooks/use-resource";
import { useWorkspace } from "@/hooks/workspace";
import { amount, persian } from "@/lib/utils";

interface ArrearsMonth {
  source_run_id: string;
  title: string;
  old_gross: string;
  new_gross: string;
  difference: string;
}

interface ArrearsPreview {
  months: ArrearsMonth[];
  skipped: { source_run_id: string; title: string; reason: string }[];
  total: string;
  overpaid: boolean;
}

const SKIP_REASONS: Record<string, string> = {
  already_applied: "قبلاً در فیش دیگری اعمال شده",
  no_contract: "قرارداد معتبر برای آن ماه وجود ندارد",
};

export function SlipArrearsDrawer({
  runId,
  slip,
  onClose,
  onApplied,
}: {
  runId: string | null;
  slip: { id: string; version: number; employee_name?: string; arrears_amount?: string } | null;
  onClose: () => void;
  onApplied: () => void;
}) {
  const workspace = useWorkspace();
  const command = useCommand();
  const companyId = workspace.company?.id ?? "";
  const base = slip && runId && companyId ? `/companies/${companyId}/payroll/runs/${runId}/slips/${slip.id}/arrears` : null;
  const preview = useResource<ArrearsPreview>(base);
  const hasExisting = Number(slip?.arrears_amount ?? "0") > 0;
  const months = preview.data?.months ?? [];
  const canApply = !!base && !!slip && months.length > 0 && !preview.data?.overpaid;

  async function apply() {
    if (!base || !slip || !canApply) return;
    await command.run(
      base,
      { method: "POST", body: { expected_version: slip.version } },
      () => {
        onApplied();
        onClose();
      },
      "مابهالتفاوت حقوق معوق به فیش اضافه شد.",
    );
  }

  async function clear() {
    if (!base || !slip) return;
    await command.run(
      base,
      { method: "DELETE", version: slip.version },
      () => {
        onApplied();
        onClose();
      },
      "مابهالتفاوت از فیش حذف شد.",
    );
  }

  return (
    <Drawer
      open={!!slip}
      onOpenChange={(open) => !open && onClose()}
      title={`مابهالتفاوت حقوق معوق ${slip?.employee_name ?? ""}`}
      footer={
        <div className="flex w-full flex-col gap-2">
          <Button className="w-full" onClick={apply} disabled={!canApply} busy={command.busy}>
            افزودن به فیش این ماه
          </Button>
          {hasExisting && (
            <Button className="w-full" variant="secondary" onClick={clear} busy={command.busy}>
              حذف مابهالتفاوت فعلی فیش
            </Button>
          )}
        </div>
      }
    >
      <div className="space-y-4">
        {hasExisting && (
          <p className="text-sm text-muted">
            مابهالتفاوت فعلی این فیش: {amount(slip?.arrears_amount ?? "0", workspace.unit)}
          </p>
        )}
        {preview.loading ? (
          <LoadingState label="در حال محاسبه مابهالتفاوت..." />
        ) : preview.error ? (
          <ErrorState message={preview.error.message} />
        ) : !months.length ? (
          <EmptyState title="مابهالتفاوتی برای ماههای قبلی این کارمند وجود ندارد." />
        ) : (
          <>
            <Table title="مابهالتفاوت ماههای قبل">
              <TableHeader>
                <TableRow>
                  <TableHead>لیست حقوق</TableHead>
                  <TableHead>ناخالص قبلی</TableHead>
                  <TableHead>ناخالص جدید</TableHead>
                  <TableHead>مابهالتفاوت</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {months.map((row) => (
                  <TableRow key={row.source_run_id}>
                    <TableCell>{row.title}</TableCell>
                    <TableCell>{amount(row.old_gross, workspace.unit)}</TableCell>
                    <TableCell>{amount(row.new_gross, workspace.unit)}</TableCell>
                    <TableCell className="font-semibold">{amount(row.difference, workspace.unit)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <div className="flex justify-between text-sm font-semibold text-primary">
              <span>جمع مابهالتفاوت ({persian(months.length)} ماه):</span>
              <span>{amount(preview.data?.total ?? "0", workspace.unit)}</span>
            </div>
            {preview.data?.overpaid && (
              <p role="alert" className="text-sm text-danger">
                جمع مابهالتفاوت منفی است (اضافهپرداخت). مبلغ را بهصورت «سایر کسورات» در فیش وارد کنید.
              </p>
            )}
          </>
        )}
        {!!preview.data?.skipped.length && (
          <ul className="space-y-1 text-xs text-muted">
            {preview.data.skipped.map((row) => (
              <li key={row.source_run_id}>
                {row.title}: {SKIP_REASONS[row.reason] ?? row.reason}
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-muted">
          مابهالتفاوت بهعنوان مزایای مشمول بیمه و مالیات به فیش این ماه اضافه و فیش دوباره محاسبه میشود.
        </p>
        {command.error && <p role="alert" className="text-sm text-danger">{command.error.message}</p>}
      </div>
    </Drawer>
  );
}
